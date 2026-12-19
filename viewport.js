(() => {
  'use strict';
  const makeIcon = path => `<svg class="ic" viewBox="0 0 24 24">${path}</svg>`;
  const left = makeIcon('<path d="M11 4L4 10l7 5M4 10h10a6 6 0 0 1 6 6"/>');
  const right = makeIcon('<path d="M13 4l7 6-7 5M20 10H10a6 6 0 0 0-6 6"/>');
  const plus = makeIcon('<path d="M12 5v14M5 12h14"/>');
  const minus = makeIcon('<path d="M5 12h14"/>');
  document.body.insertAdjacentHTML('beforeend', `<div class="g" id="viewControls" aria-label="虚拟摄像头视角"><span class="view-caption">3D 机位</span><capsule-toggle id="viewToggleInline" height="118" grid borderless title="切换俯拍与取景模式"></capsule-toggle><button id="viewOverhead" class="on" hidden>俯拍</button><button id="viewLens" hidden>取景</button><button id="openViewPod" hidden title="3D 机位开关" aria-label="打开 3D 机位开关">3D</button><div class="view-adjust"><button id="orbitLeft" title="向左旋转虚拟机位" aria-label="向左旋转虚拟机位">${left}</button><button id="orbitRight" title="向右旋转虚拟机位" aria-label="向右旋转虚拟机位">${right}</button><button id="zoomIn" title="拉近虚拟机位" aria-label="拉近虚拟机位">${plus}</button><button id="zoomOut" title="拉远虚拟机位" aria-label="拉远虚拟机位">${minus}</button></div></div>`);
  document.body.insertAdjacentHTML('beforeend', `<dialog id="viewPod" class="capsule-dialog capsule-view-dialog" aria-labelledby="viewPodTitle"><div class="capsule-dialog-head"><div><span>CAPSULE CAMERA</span><h2 id="viewPodTitle">3D 机位开关</h2><p>OFF 俯拍搭景 · ON 进入取景</p></div><button id="closeViewPod" aria-label="关闭 3D 机位开关">✕</button></div><capsule-toggle id="viewToggle" height="390" grid borderless title="切换俯拍与取景模式"></capsule-toggle><p class="capsule-dialog-note">开关只切换现有虚拟机位，不会开启真实摄像头。</p><div class="capsule-dialog-actions"><button id="viewPodOverhead">切到俯拍</button><button id="viewPodLens">切到取景</button><button id="finishViewPod">返回片场</button></div></dialog>`);
  mon.innerHTML = `<div class="camera-screen"><video id="realCamera" autoplay playsinline muted></video><div class="camera-placeholder">${ic('cam')}<span>真实摄像头未连接</span><button id="startRealCamera">开启摄像头</button></div></div><div class="camera-label"><span class="camera-state"></span><strong>真实摄像头</strong><button id="stopRealCamera">关闭</button></div><p class="camera-error" role="status" hidden></p>`;
  const q = id => document.getElementById(id), real = q('realCamera'), cameraScreen = mon.querySelector('.camera-screen'), cameraError = mon.querySelector('.camera-error');
  let stream = null, starting = false;
  function showCameraStatus(active) {
    cameraScreen.classList.toggle('active',active); mon.querySelector('.camera-state').classList.toggle('connected',active); q('stopRealCamera').classList.toggle('visible',active);
  }
  function stopCamera() {
    if(stream) stream.getTracks().forEach(track=>track.stop());
    stream=null;real.srcObject=null;showCameraStatus(false);
  }
  q('startRealCamera').onclick = async()=>{
    if(starting || stream) return;
    cameraError.hidden=true;
    if(!navigator.mediaDevices?.getUserMedia){cameraError.textContent='请通过 localhost 或 HTTPS 打开，并使用支持摄像头的浏览器。';cameraError.hidden=false;return;}
    starting=true;q('startRealCamera').disabled=true;
    try {
      stream=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:1280},height:{ideal:720}},audio:false});
      real.srcObject=stream;await real.play();showCameraStatus(true);
      stream.getVideoTracks().forEach(track=>track.addEventListener('ended',stopCamera));
    }catch(e){stopCamera(); cameraError.textContent=e.name==='NotAllowedError'?'未获摄像头权限，请在浏览器中允许访问。':`无法连接摄像头：${e.message}`;cameraError.hidden=false;}
    finally{starting=false;q('startRealCamera').disabled=false;}
  };
  q('stopRealCamera').onclick=stopCamera;
  window.addEventListener('pagehide',stopCamera);

  const originalDraw=draw;
  draw=function(){
    originalDraw();
    stage.classList.toggle('lens',shoot);
    q('viewOverhead').classList.toggle('on',!shoot);q('viewLens').classList.toggle('on',shoot);
    $('#hint').textContent=shoot?'拖动主画面旋转虚拟机位 · 滚轮缩放 · 空格拍摄':'虚拟摄像头 · 俯拍 ｜ 拖动编辑积木与机位';
  };
  const setView=lens=>{if(shoot!==lens){shoot=lens;draw();fade()}q('viewToggle').post?.({type:'cc:toggle',checked:shoot});q('viewToggleInline').post?.({type:'cc:toggle',checked:shoot});};
  q('viewToggleInline').addEventListener('change',e=>setView(e.detail.checked));
  const viewPod=q('viewPod');
  q('openViewPod').onclick=()=>{viewPod.showModal();q('viewToggle').post?.({type:'cc:toggle',checked:shoot});q('viewToggle').wake?.(5000)};
  q('closeViewPod').onclick=q('finishViewPod').onclick=()=>viewPod.close();
  q('viewPodOverhead').onclick=()=>setView(false);
  q('viewPodLens').onclick=()=>setView(true);
  q('viewToggle').addEventListener('change',e=>setView(e.detail.checked));
  viewPod.addEventListener('keydown',e=>e.stopPropagation());
  q('viewOverhead').onclick=()=>setView(false);
  q('viewLens').onclick=()=>setView(true);
  function orbit(delta=0,scale=1){
    const x=state.x-state.a,y=state.y-state.b;
    const angle=Math.atan2(y,x)+delta,dist=Math.max(100,Math.min(560,Math.hypot(x,y)*scale));
    state.x=state.a+Math.cos(angle)*dist;state.y=state.b+Math.sin(angle)*dist;
    shoot=true;draw();
  }
  q('orbitLeft').onclick=()=>orbit(-Math.PI/10);
  q('orbitRight').onclick=()=>orbit(Math.PI/10);
  q('zoomIn').onclick=()=>orbit(0,.82);
  q('zoomOut').onclick=()=>orbit(0,1.22);
  const originalDown=stage.onpointerdown,originalMove=stage.onpointermove,originalLost=stage.onlostpointercapture;
  let lensDrag=null;
  stage.onpointerdown=e=>{
    if(!shoot){originalDown(e);return;}
    lensDrag={x:e.clientX,y:e.clientY};stage.setPointerCapture(e.pointerId);
  };
  stage.onpointermove=e=>{
    if(!lensDrag){originalMove(e);return;}
    const dx=e.clientX-lensDrag.x,dy=e.clientY-lensDrag.y;lensDrag={x:e.clientX,y:e.clientY};
    orbit(dx*.009,Math.exp(dy*.004));
  };
  stage.onlostpointercapture=e=>{lensDrag=null;originalLost(e);};
  stage.addEventListener('wheel',e=>{if(shoot){e.preventDefault();orbit(0,Math.exp(e.deltaY*.001));}},{passive:false});
  draw();
})();
