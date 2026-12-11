"use strict";
const PIN="e611b98e6750820a9c8f9bdc6b9d1b08e8c302050894ccaf1d6225bd60183924";
const $=id=>document.getElementById(id), set=(id,value)=>{$(id).textContent=value;};
const S="http://www.w3.org/2000/svg";
let data, chosenProfile, chosenPoint, variable="TEMP", view3d=null;
const fmt=(n,d=3)=>Number(n).toFixed(d);
const pointsFor=cycle=>data.points.filter(p=>p.cycle===cycle);
const profileFor=cycle=>data.profiles.find(p=>p.cycle===cycle);
function svg(tag,attrs={},content){const n=document.createElementNS(S,tag);Object.entries(attrs).forEach(([k,v])=>n.setAttribute(k,String(v)));if(content!==undefined)n.textContent=content;return n;}
function line(root,x1,y1,x2,y2,cls="gridline",attrs={}){root.append(svg("line",{x1,y1,x2,y2,class:cls,...attrs}));}
function label(root,x,y,value,attrs={}){root.append(svg("text",{x,y,class:"plottext",...attrs},value));}
function clickable(node,description,callback){node.setAttribute("role","button");node.setAttribute("tabindex","0");node.setAttribute("aria-label",description);node.classList.add("chartmark");node.addEventListener("click",callback);node.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();callback();}});return node;}
function extent(a){return [Math.min(...a),Math.max(...a)];}
function scale(v,lo,hi,start,end){return start+(v-lo)/(hi-lo||1)*(end-start);}
const tempColor=v=>{const [lo,hi]=extent(data.points.map(p=>p.measurement.TEMP.value));const t=Math.max(0,Math.min(1,(v-lo)/(hi-lo||1)));return "hsl("+Math.round(206-181*t)+",70%,55%)";};
function summary(value,name){const d=document.createElement("div"),v=document.createElement("strong"),l=document.createElement("span");v.textContent=value;l.textContent=name;d.append(v,l);$("summary").append(d);}
function mapView(){
 const root=$("map");root.replaceChildren();const [minX,maxX]=extent(data.profiles.map(p=>p.longitude));const [minY,maxY]=extent(data.profiles.map(p=>p.latitude));
 const x=v=>scale(v,minX-.3,maxX+.3,55,385), y=v=>scale(v,minY-.3,maxY+.3,270,26);
 line(root,55,26,55,270,"axis");line(root,55,270,385,270,"axis");
 for(let i=Math.ceil(minX);i<=Math.floor(maxX);i++){line(root,x(i),26,x(i),270);label(root,x(i),286,String(i),{"text-anchor":"middle"});}
 for(let i=Math.ceil(minY);i<=Math.floor(maxY);i++){line(root,55,y(i),385,y(i));label(root,48,y(i)+3,String(i),{"text-anchor":"end"});}
 label(root,220,305,"Longitude (°E)",{"text-anchor":"middle"});label(root,13,150,"Latitude (°N)",{transform:"rotate(-90 13 150)","text-anchor":"middle"});
 for(const p of data.profiles){
  const selected=p.cycle===chosenProfile.cycle, fill=p.eligible?"#0b9b96":"#c46b6b";
  const marker=p.eligible?svg("circle",{cx:x(p.longitude),cy:y(p.latitude),r:selected?8:5.5,fill,stroke:selected?"#f5ac36":"#173145","stroke-width":selected?3:1}):svg("rect",{x:x(p.longitude)-6,y:y(p.latitude)-6,width:12,height:12,fill,stroke:selected?"#f5ac36":"#173145","stroke-width":selected?3:1});
  root.append(clickable(marker,"Cycle "+p.cycle+", "+p.eligible+" admitted levels",()=>selectProfile(p.cycle)));
  label(root,x(p.longitude)+9,y(p.latitude)-8,"C"+p.cycle);
 }
}
function profilePlot(){
 const root=$("plot");root.replaceChildren();
 const ps=pointsFor(chosenProfile.cycle);
 if(!ps.length){label(root,210,140,"ABSTAIN · no admitted levels",{"text-anchor":"middle","font-size":"14"});label(root,210,161,"No measurement plotted.",{"text-anchor":"middle"});set("plotNote","Cycle "+chosenProfile.cycle+" has "+chosenProfile.rejected+" rejected levels. No numerical values are asserted.");return;}
 const xs=ps.flatMap(p=>[p.measurement[variable].value-p.measurement[variable].error,p.measurement[variable].value+p.measurement[variable].error]);const [lo,hi]=extent(xs);
 const min=lo-(hi-lo)*.05,max=hi+(hi-lo)*.05;
 const pmax=Math.ceil(Math.max(...ps.map(p=>p.measurement.PRES.value+p.measurement.PRES.error))/500)*500;
 const x=v=>scale(v,min,max,60,385),y=v=>scale(v,0,pmax,32,267);
 line(root,60,32,60,267,"axis");line(root,60,267,385,267,"axis");
 for(let i=0;i<=4;i++){const v=min+(max-min)*i/4;line(root,x(v),32,x(v),267);label(root,x(v),284,fmt(v,variable==="TEMP"?1:2),{"text-anchor":"middle"});}
 for(let p=0;p<=pmax;p+=500){line(root,60,y(p),385,y(p));label(root,54,y(p)+3,String(p),{"text-anchor":"end"});}
 label(root,14,150,"Pressure (dbar)",{transform:"rotate(-90 14 150)","text-anchor":"middle"});
 label(root,222,304,variable==="TEMP"?"Adjusted temperature (°C)":"Adjusted salinity (psu)",{"text-anchor":"middle"});
 for(const p of ps){
  const m=p.measurement[variable],pr=p.measurement.PRES,selected=chosenPoint?.id===p.id;
  line(root,x(m.value-m.error),y(pr.value),x(m.value+m.error),y(pr.value),"axis",{opacity:.7});
  line(root,x(m.value),y(pr.value-pr.error),x(m.value),y(pr.value+pr.error),"axis",{opacity:.7});
  const mark=svg("circle",{cx:x(m.value),cy:y(pr.value),r:selected?5.8:3.6,fill:tempColor(p.measurement.TEMP.value),stroke:selected?"#f5ac36":"#173145","stroke-width":selected?2.4:.5});
  root.append(clickable(mark,"Stored level "+p.level+", "+fmt(pr.value,1)+" dbar, "+fmt(m.value)+" "+m.units,()=>selectPoint(p.id)));
 }
 set("plotNote","54 admitted observations. Horizontal whiskers: source-reported adjusted "+(variable==="TEMP"?"temperature":"salinity")+" error; vertical whiskers: pressure error. Small errors may be subpixel at this scale.");
}
function graph(){
 const p=chosenProfile, pt=chosenPoint, cases=data.comparisons.filter(c=>c.query[0]===p.cycle&&(!pt||c.query[1]===pt.level));
 const nodes=[["Pinned source","Float "+p.float_wmo+" · cycle "+p.cycle+" · profile "+p.profile_index],["Deterministic QC",p.eligible?p.eligible+" eligible stored levels":p.rejected+" rejected · no eligible levels"],["Recorded model",cases.length?cases.map(c=>c.query[2]+": "+c.proposal).join(" · "):"Not evaluated at this selection"],["Scientific decision",pt?"Admitted measured record"+(cases.length?" · model gate: "+cases.map(c=>c.gate).join(", "):""):"ABSTAIN · no measurement"]];
 const root=$("graph");root.replaceChildren();
 for(const [title,desc] of nodes){const d=document.createElement("div"),h=document.createElement("strong"),s=document.createElement("span");d.className="evidence-node";h.textContent=title;s.textContent=desc;d.append(h,s);root.append(d);}
 const payload={profile:{cycle:p.cycle,profile_index:p.profile_index,latitude:p.latitude,longitude:p.longitude,time_utc:p.time_utc,status:p.status,eligible:p.eligible,rejected:p.rejected,rejection_reason_counts:p.rejection_reason_counts},measurement:pt?.measurement||null,stored_level:pt?.level??null,recorded_model_cases:cases,source_sha256:p.source_sha256,source_receipt_sha256:p.receipt_sha256};
 set("details",JSON.stringify(payload,null,2));$("source").replaceChildren();
 const a=document.createElement("a");a.href=p.source_url;a.textContent="Original Argo NetCDF file";$("source").append(a,document.createTextNode(" · source SHA-256: "+p.source_sha256));
}
function update(){mapView();profilePlot();graph();if(view3d)view3d.update();}
function selectProfile(cycle,recordId){
 chosenProfile=profileFor(Number(cycle));if(!chosenProfile)return;
 $("profile").value=String(cycle);$("level").replaceChildren();
 const ps=pointsFor(chosenProfile.cycle);ps.forEach(p=>$("level").add(new Option("Level "+p.level+" · "+fmt(p.measurement.PRES.value,1)+" dbar",p.id)));
 chosenPoint=ps.find(p=>p.id===recordId)||ps[0]||null;
 if(chosenPoint)$("level").value=chosenPoint.id;
 else $("level").add(new Option("No admitted level",""));
 $("level").disabled=!chosenPoint;update();
}
function selectPoint(id){const p=data.points.find(x=>x.id===id);if(p)selectProfile(p.cycle,id);}
function init3d(){
 const T=window.THREE, host=$("scene");
 if(!T||T.REVISION!=="160")throw Error("vendored renderer unavailable");
 const renderer=new T.WebGLRenderer({antialias:true});renderer.setPixelRatio(Math.min(devicePixelRatio,2));renderer.setClearColor(0x0b1b2a);host.replaceChildren(renderer.domElement);
 const scene=new T.Scene(),camera=new T.PerspectiveCamera(40,1,.1,100),group=new T.Group();scene.add(group);
 const [loX,hiX]=extent(data.profiles.map(p=>p.longitude)),[loZ,hiZ]=extent(data.profiles.map(p=>p.latitude));
 const maxP=Math.ceil(data.diagnostics.pressure_max/500)*500;
 const px=v=>scale(v,loX,hiX,-3.2,3.2),pz=v=>scale(v,loZ,hiZ,2.7,-2.7),py=p=>-5.4*p/maxP;
 const lines=[];function seg(x1,y1,z1,x2,y2,z2){lines.push(x1,y1,z1,x2,y2,z2);}
 for(let i=0;i<=5;i++){const x=-3.2+6.4*i/5,z=-2.7+5.4*i/5;seg(x,0,-2.7,x,0,2.7);seg(-3.2,0,z,3.2,0,z);}
 for(let p=0;p<=maxP;p+=500){const y=py(p);seg(-3.2,y,-2.7,3.2,y,-2.7);seg(-3.2,y,-2.7,-3.2,y,2.7);}
 seg(-3.2,0,-2.7,-3.2,py(maxP),-2.7);
 const geo=new T.BufferGeometry();geo.setAttribute("position",new T.Float32BufferAttribute(lines,3));group.add(new T.LineSegments(geo,new T.LineBasicMaterial({color:0x45697c,transparent:true,opacity:.58})));
 const candidates=[];const pointGeo=new T.SphereGeometry(.048,10,8),rejectGeo=new T.BoxGeometry(.17,.13,.17),surfaceGeo=new T.SphereGeometry(.11,12,8);
 for(const p of data.profiles){
  const marker=new T.Mesh(p.eligible?surfaceGeo:rejectGeo,new T.MeshBasicMaterial({color:p.eligible?0x27b5a8:0xd87373}));
  marker.position.set(px(p.longitude),0,pz(p.latitude));marker.userData={cycle:p.cycle,kind:"profile"};group.add(marker);candidates.push(marker);
  if(p.eligible){const pts=pointsFor(p.cycle);const end=py(Math.max(...pts.map(t=>t.measurement.PRES.value)));const g=new T.BufferGeometry().setFromPoints([marker.position.clone(),new T.Vector3(marker.position.x,end,marker.position.z)]);group.add(new T.Line(g,new T.LineBasicMaterial({color:0x507687,opacity:.7,transparent:true})));}
 }
 for(const p of data.points){
  const meta=profileFor(p.cycle),mesh=new T.Mesh(pointGeo,new T.MeshBasicMaterial({color:new T.Color(tempColor(p.measurement.TEMP.value))}));
  mesh.position.set(px(meta.longitude),py(p.measurement.PRES.value),pz(meta.latitude));mesh.userData={id:p.id,kind:"point"};group.add(mesh);candidates.push(mesh);
 }
 const ring=new T.Mesh(new T.SphereGeometry(.105,16,12),new T.MeshBasicMaterial({color:0xf5b746,wireframe:true}));group.add(ring);
 function draw(){
  const width=host.clientWidth,height=host.clientHeight;if(!width||!height)return;
  renderer.setSize(width,height,false);camera.aspect=width/height;camera.updateProjectionMatrix();
  const yaw=Number($("yaw").value)*Math.PI/180,pitch=Number($("pitch").value)*Math.PI/180,radius=18;
  camera.position.set(radius*Math.cos(pitch)*Math.sin(yaw),-2.7+radius*Math.sin(pitch),radius*Math.cos(pitch)*Math.cos(yaw));camera.lookAt(0,-2.7,0);renderer.render(scene,camera);
 }
 function update3d(){const match=candidates.find(m=>chosenPoint?m.userData.id===chosenPoint.id:m.userData.kind==="profile"&&m.userData.cycle===chosenProfile.cycle);if(match)ring.position.copy(match.position);draw();}
 $("yaw").disabled=false;$("pitch").disabled=false;$("yaw").addEventListener("input",draw);$("pitch").addEventListener("input",draw);
 const ray=new T.Raycaster(),pointer=new T.Vector2();
 renderer.domElement.addEventListener("click",e=>{const r=renderer.domElement.getBoundingClientRect();pointer.set((e.clientX-r.left)/r.width*2-1,-(e.clientY-r.top)/r.height*2+1);ray.setFromCamera(pointer,camera);const hit=ray.intersectObjects(candidates,false)[0];if(hit){const m=hit.object.userData;if(m.kind==="point")selectPoint(m.id);else selectProfile(m.cycle);}});
 new ResizeObserver(draw).observe(host);
 renderer.domElement.addEventListener("webglcontextlost",e=>{e.preventDefault();set("sceneStatus","3D unavailable · use the linked 2D views.");$("yaw").disabled=true;$("pitch").disabled=true;view3d=null;});
 set("sceneStatus","3D renderer ready · "+data.points.length+" admitted points; four rejected surface markers.");
 set("axes","Longitude "+fmt(loX)+" to "+fmt(hiX)+"°E · latitude "+fmt(loZ)+" to "+fmt(hiZ)+"°N · pressure 0–"+maxP+" dbar (schematic display scales).");
 return{update:update3d};
}
async function start(){
 const r=await fetch("atlas.json",{cache:"no-store",credentials:"omit"});if(!r.ok)throw Error("atlas unavailable");const raw=await r.arrayBuffer();if(raw.byteLength>100000)throw Error("atlas size limit");
 const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",raw)),n=>n.toString(16).padStart(2,"0")).join("");if(hash!==PIN)throw Error("atlas integrity mismatch");
 data=JSON.parse(new TextDecoder().decode(raw));if(data.schema!=="szl.yarqa.ocean-evidence-atlas/v1"||data.points.length!==54||data.profiles.length!==5||data.comparisons.length!==13)throw Error("atlas contract mismatch");
 summary("54","admitted levels");summary("220","rejected levels");summary("5","source receipts");summary("13","recorded model cases");
 data.profiles.forEach(p=>$("profile").add(new Option("Cycle "+p.cycle+" · "+p.eligible+"/"+p.levels+" admitted",String(p.cycle))));
 $("profile").addEventListener("change",()=>selectProfile($("profile").value));$("level").addEventListener("change",()=>selectPoint($("level").value));$("variable").addEventListener("change",()=>{variable=$("variable").value;profilePlot();});
 $("controls").disabled=false;selectProfile(50);
 try{view3d=init3d();view3d.update();}catch(e){$("scene").replaceChildren();set("sceneStatus","3D unavailable · use the linked 2D map, profile chart and selectors.");$("yaw").disabled=true;$("pitch").disabled=true;}
 set("status","MEASURED · ATLAS SHA-256 VERIFIED");
}
start().catch(e=>{$("controls").disabled=true;$("yaw").disabled=true;$("pitch").disabled=true;for(const id of ["summary","map","plot","scene","graph","source"])$(id).replaceChildren();set("status","UNAVAILABLE · "+e.message);set("sceneStatus","No verified 3D data.");set("details","No verified observation admitted.");});
