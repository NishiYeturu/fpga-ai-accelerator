"use strict";
const $ = id => document.getElementById(id);
const token = location.hash.slice(1);
const camera = new GestureVision();
const video = $("video"), ctx = $("screen").getContext("2d");
const crop = document.createElement("canvas");
crop.width = crop.height = 160;
const small = crop.getContext("2d", {willReadFrequently:true});
const names = ["Open palm", "Fist", "Peace sign"];
const tips = [
  "Spread all five fingers, keeping your wrist at the bottom of the square.",
  "Make a closed fist with your thumb outside. Use the same hand each time.",
  "Hold up two fingers in a wide V. Keep the others folded."
];
const slots = names.map((_, i) => $("pose"+i));
let phase = 0, port = null, armed = false, templates = [], capture = null;
let stream = null, starting = false, busy = false, connecting = false, changing = false;
let current = null, lastFrame = 0, generation = 0, lastPing = 0, lastTime = -1;
let serial = Promise.resolve();
function warn(s="") {
  $("error").hidden = !s;
  $("error").textContent = s;
}
function buttons() {
  $("connect").textContent = connecting ? "Checking…" : port ? "Disconnect" : "Connect FPGA";
  $("connect").disabled = connecting || changing || !!capture;
  $("link").textContent = port ? "FPGA · " + port : "CPU preview";
  $("link").classList.toggle("on", !!port);
  $("arm").disabled = phase !== 5 || !port || changing || connecting || document.hidden;
  $("arm").classList.toggle("on", armed);
  $("arm").textContent = armed ? "Disable media keys" : "Enable media keys";
  $("mode").textContent = armed ? "Keys enabled" : "Preview only";
  $("mode").classList.toggle("on", armed);
  $("keyHint").textContent = armed ? "Press Esc or leave this tab to disable keys." :
    !port ? "Connect your FPGA and finish setup to enable keys." :
    phase < 5 ? "Finish teaching the three poses first." : "Preview each action before enabling Windows media keys.";
  $("go").disabled = starting || !!capture || connecting || changing;
  $("reset").disabled = connecting || changing;
  $("position").disabled = phase > 1 || !!capture;
}
function displaySetup() {
  $("stop").hidden = !stream;
  $("cover").hidden = !!stream;
  $("live").classList.toggle("on", !!stream);
  $("reset").hidden = phase < 2 && !capture;
  $("feedback").hidden = !stream;
  $("bar").hidden = phase !== 5 && !capture;
  $("bar").value = 0;
  $("step").textContent = phase === 5 ? "Live recognition" : "Setup · " + (phase+1) + " of 5";
  $("go").hidden = phase === 5;
  $("result").hidden = true;
  if (phase === 0) {
    $("title").textContent = "Start your camera";
    $("help").textContent = "Choose a still background that contrasts with your hand. Practice in CPU preview or connect your programmed board.";
    $("go").textContent = starting ? "Waiting for permission…" : "Start camera";
  } else if (phase === 1) {
    $("title").textContent = "Capture the background";
    $("help").textContent = "Keep your hand and face outside the square. Pick a target position below the camera, then capture the empty area.";
    $("go").textContent = "Capture background";
    $("feedback").textContent = "Keep the square empty";
  } else if (phase < 5) {
    $("title").textContent = "Teach a " + names[phase-2].toLowerCase();
    if (phase === 2) $("title").textContent = "Teach an open palm";
    $("help").textContent = tips[phase-2] + " Press Space and hold still.";
    $("go").textContent = "Capture " + names[phase-2].toLowerCase();
  } else {
    $("title").textContent = "Ready to practice";
    $("help").textContent = "Hold a pose for 0.6 seconds. Take your hand out of the square between commands.";
    $("result").textContent = "Waiting for a gesture";
    $("result").hidden = false;
  }
  slots.forEach((el,i) => {
    el.classList.toggle("active", i === phase-2 && phase < 5);
    const c = el.querySelector("canvas");
    c.hidden = !templates[i];
    el.querySelector("span").hidden = !!templates[i];
    if (templates[i]) grid(c, templates[i]);
    el.querySelector("b").textContent = templates[i] ? "Saved" : i === phase-2 ? "Teach now" : "—";
  });
  buttons();
}
function grid(canvas, row) {
  const g=canvas.getContext("2d");
  g.fillStyle="#152d28"; g.fillRect(0,0,64,64);
  for(let i=0; i<64; i++){
    const f = row ? row[i]/127 : 0;
    g.fillStyle="rgb(" + [29+171*f,55+194*f,48+103*f].map(Math.round).join(",") + ")";
    g.fillRect((i%8)*8, Math.floor(i/8)*8, 7, 7);
  }
}
function api(op, fields={}, unloading=false) {
  const doPost = async () => {
    const res = await fetch("/api", {method:"POST", headers:{"Content-Type":"application/json","X-Pad":token},
      body: JSON.stringify({op, ...fields}),keepalive:unloading});
    const data=await res.json();
    if ("port" in data) port=data.port;
    if ("armed" in data) armed=data.armed;
    buttons();
    if (!res.ok) throw new Error(data.error || "Local controller error.");
    return data;
  };
  if (unloading) return doPost();
  const job=serial.then(doPost);
  serial=job.catch(()=>{});
  return job;
}
function failure(e) {
  armed=false; buttons();
  warn(e.message === "Failed to fetch" ? "Local controller stopped. Reopen start.cmd and use the new tab." : e.message);
}
async function start(){
  if (starting || stream) return;
  warn(); starting=true; displaySetup();
  const myGen=++generation;
  try {
    if(!navigator.mediaDevices?.getUserMedia) throw new Error("Use the local address from start.cmd in Edge or Chrome.");
    const source=await navigator.mediaDevices.getUserMedia({
      video:{width:{ideal:1280},height:{ideal:720},facingMode:"user"}, audio:false});
    if(myGen!==generation || document.hidden){source.getTracks().forEach(t=>t.stop());return;}
    stream=source; video.srcObject=source;
    await video.play();
    if(myGen!==generation) return;
    source.getVideoTracks()[0].onended=()=>{stop();warn("Camera disconnected. Start the camera again.");};
    phase=1; lastTime=-1;
  } catch(e) {
    if(myGen!==generation) return;
    stop();
    warn(e.name==="NotAllowedError" ? "Camera blocked. Allow this page to use your camera in the address bar and in Windows camera privacy settings." :
      e.name==="NotFoundError" ? "No camera found. Connect a webcam and try again." :
      e.name==="NotReadableError" ? "Camera unavailable. Close other camera apps and retry." : e.message);
  } finally {starting=false; displaySetup();}
}
function clearLearning(){
  generation++; capture=null; current=null; templates=[]; camera.reset(); armed=false;
  grid($("grid")); $("timing").textContent="Waiting for a hand";
  phase=stream?1:0;
  displaySetup();
}
function stop(){
  if (stream) stream.getTracks().forEach(t=>t.stop());
  video.srcObject=null; stream=null; starting=false; clearLearning(); port=null;
  ctx.clearRect(0,0,800,560);small.clearRect(0,0,160,160);
  buttons(); api("stop").catch(failure);
}
function mirror(){
  const vw=video.videoWidth, vh=video.videoHeight;
  const zoom=Math.max(800/vw,560/vh), w=vw*zoom, h=vh*zoom;
  ctx.setTransform(-1,0,0,1,800,0);
  ctx.drawImage(video,(800-w)/2,(560-h)/2,w,h);
  ctx.resetTransform();
  const sx=[28,180,332][Number($("position").value)], sy=32, size=440;
  small.drawImage($("screen"),sx,sy,size,size,0,0,160,160);
  const frame=small.getImageData(0,0,160,160).data;
  current=phase>=2?camera.extract(frame):null;
  ctx.beginPath();
  ctx.rect(0,0,800,560);ctx.rect(sx,sy,size,size);
  ctx.fillStyle="rgba(8,27,24,.54)";ctx.fill("evenodd");
  ctx.strokeStyle=current?.status==="ok"?"#c8f997":"#ffffff";
  ctx.lineWidth=3;ctx.strokeRect(sx,sy,size,size);
  if(current?.box && current.status==="ok"){
    const [x,y,bw,bh]=current.box;
    ctx.setLineDash([8,6]);ctx.lineWidth=2;
    ctx.strokeRect(sx+x*2.75,sy+y*2.75,bw*2.75,bh*2.75);
    ctx.setLineDash([]);
  }
  grid($("grid"),current?.features);
  return frame;
}
function difference(a,b) {return a.reduce((s,v,i)=>s+(v-b[i])**2,0)/64;}
function take(){
  if($("go").disabled || phase===5) return;
  if(phase===0) return start();
  warn();
  if(phase===1) camera.reset();
  capture={ready:performance.now()+850,rows:[]};
  $("bar").hidden=false; $("bar").value=0;
  $("go").textContent="Hold still…";$("reset").hidden=false;buttons();
}
async function captureFrame(frame, now){
  const c=capture, myGen=generation;
  if(now<c.ready){
    $("feedback").textContent=phase===1?"Keep the square empty":"Hold your "+names[phase-2].toLowerCase()+" steady";
    return;
  }
  if(now-c.ready>8000){
    capture=null;displaySetup();warn("Couldn’t get a steady sample. Check the square and try again.");return;
  }
  let n;
  if(phase===1) n=camera.learn(frame);
  else {
    if(current.status!=="ok"){
      c.rows=[];$("bar").value=0;$("feedback").textContent=current.hint;return;
    }
    const x=current.features;
    if (c.rows.length && difference(x,c.rows[0])>22**2) c.rows=[];
    n=c.rows.push(x);
  }
  $("bar").value=n/12;
  $("feedback").textContent="Capturing · "+n+" of 12";
  if(n<12) return;
  if(phase>1){
    const form=Array.from({length:64},(_,i)=>Math.round(c.rows.reduce((s,r)=>s+r[i],0)/12));
    const same=templates.findIndex(t=>difference(form,t)<14**2);
    if(same>=0){
      capture=null; displaySetup();
      warn("That looked like your "+names[same].toLowerCase()+". Try again with a more distinct shape.");return;
    }
    if(phase===4){
      try {await api("teach",{templates:[...templates,form]});}
      catch(e){capture=null;displaySetup();failure(e);return;}
      if(myGen!==generation) return;
    }
    templates.push(form);
  }
  phase++; capture=null; displaySetup();
}
function feedback(d){
  const label=names[d.winner];
  const phrases={release:"Move your hand out of the square",ready:"Show a gesture",
    trigger:label+" recognized",holding:label+" · Hold steady",adjust:current?.hint,unknown:"Unclear pose · Try again"};
  $("feedback").textContent=phrases[d.status] || "Waiting";
  $("bar").value=d.progress;
  $("title").textContent=d.status==="holding" || d.status==="trigger" ? label :
    d.status==="release"?"Clear the square":d.status==="ready"?"Ready for a gesture":"Check your pose";
  if(d.action) $("result").textContent=(d.sent?"Key sent · ":"Preview · ")+d.action;
  $("timing").textContent=d.elapsed!=null ? d.elapsed.toFixed(1)+" ms round trip" :
    d.scores?"CPU prediction":"Waiting for a hand";
  slots.forEach((el,i)=>{
    const hot=i===d.winner && ["trigger","holding"].includes(d.status);
    el.classList.toggle("active",hot);
    el.querySelector("b").textContent=hot?"Match":"Saved";
  });
}
async function tick(now) {
  requestAnimationFrame(tick);
  if (busy || document.hidden || !stream || video.readyState<2 || now-lastFrame<66 || lastTime===video.currentTime) return;
  busy=true; lastFrame=now;lastTime=video.currentTime;
  const myGen=generation;
  try {
    const frame=mirror();
    if(capture) await captureFrame(frame,now);
    else if(phase===5 && !connecting && !changing) {
      const data=await api("frame",{state:current.status,x:current.features});
      if(generation===myGen && phase===5 && !document.hidden) feedback(data);
    } else if (phase>1 && phase<5){
      $("feedback").textContent=current.status==="ok"?"Hand in view · Press Space":current.hint;
      $("timing").textContent=current.status==="ok"?"Hand in view":"Waiting for a hand";
    }
  } catch(e){failure(e);}
  finally{busy=false;}
}
$("go").onclick=take;
$("stop").onclick=stop;
$("reset").onclick=()=>{warn();clearLearning();api("reset").catch(failure);};
$("connect").onclick=async()=>{
  if(connecting || changing) return;
  warn(); connecting=true; buttons();
  try{await api(port?"disconnect":"connect");}
  catch(e){failure(e);}
  finally {connecting=false;buttons();}
};
async function keys(enable) {
  changing=true;buttons();
  try {await api(enable?"arm":"disarm");}
  catch(e){failure(e);}
  finally {changing=false;buttons();}
}
$("arm").onclick=()=>keys(!armed);
window.addEventListener("keydown",e=>{
  if(e.key==="Escape"){e.preventDefault();keys(false);}
  else if(e.code==="Space" && e.target.tagName!=="SELECT" && phase<5 && !e.repeat) {e.preventDefault();take();}
});
document.addEventListener("visibilitychange",()=>{
  if(document.hidden){
    if(capture){capture=null;displaySetup();}
    keys(false);
  } else api("status").catch(failure);
});
window.addEventListener("pagehide",()=>{
  if(stream) stream.getTracks().forEach(t=>t.stop());
  api("stop",{},true).catch(()=>{});
});
setInterval(()=>{
  if(document.hidden) return;
  if(stream && phase===5){
    if(performance.now()-lastFrame>1400 && armed) keys(false);
  }else if(port || performance.now()-lastPing>12000){
    lastPing=performance.now();api("status").catch(failure);
  }
},3000);
grid($("grid"));displaySetup();
api("stop").catch(failure);
requestAnimationFrame(tick);
