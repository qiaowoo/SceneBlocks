(() => {
  'use strict';
  const q=id=>document.getElementById(id), drawer=q('assetDrawer'), launcher=q('openAssets'), tabs=q('assetTabs'), content=q('assetContent');
  const categories=['全部','交通工具','动物','人物','自然植物','建筑','其他道具'];
  const tabList=['内置素材','我的素材','AI 创作'];
  let tab=0, category='全部', query='', physicalMode=false, pendingModel=null, files=[], busy=false;
  const fileUrls=[];
  const context=q('assetContext');
  function setOpen(open){
    drawer.hidden=!open; document.body.classList.toggle('assets-open',open); launcher.classList.toggle('on',open);
    launcher.setAttribute('aria-expanded',String(open));
    if(open)render();
  }
  launcher.onclick=()=>setOpen(drawer.hidden);
  q('closeAssets').onclick=()=>setOpen(false);
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!drawer.hidden)setOpen(false)});
  drawer.addEventListener('keydown',e=>{if(e.code==='Space'&&e.target.matches('input,textarea'))e.stopPropagation()});
  function chosen(){return selected==='primary'?state.model:state.extras?.find(o=>o.id===selected)?.model}
  function currentName(){return chosen()?MODELS[chosen()][0]:null}
  function updateContext(){
    const name=currentName();
    context.replaceChildren(document.createTextNode(physicalMode?(pendingModel?'等待积木追踪器识别晃动事件':'选择模型后，晃动积木完成绑定'):(name?'已选中 '+name+' · 点击素材替换':'未选中物体 · 点击素材新增')));
    const mode=document.createElement('button');mode.textContent=physicalMode?'取消绑定':'晃动积木绑定';mode.type='button';
    mode.onclick=()=>{physicalMode=!physicalMode;pendingModel=null;updateContext()};
    context.append(mode);
    content.querySelectorAll('[data-m]').forEach(b=>b.classList.toggle('on',b.dataset.m===chosen()));
  }
  window.updateAssetContext=updateContext;
  function applyModel(model){
    if(physicalMode){pendingModel=model;updateContext();return}
    if(selected==='primary'){state.model=model}
    else if(selected&&state.extras.some(o=>o.id===selected)){state.extras=state.extras.map(o=>o.id===selected?{...o,model}:o)}
    else {
      const id='virtual-'+(++extraSerial),n=state.extras.length;
      const positions=[[420,305],[640,320],[535,390],[350,375],[715,300]];
      const [a,b]=positions[n%positions.length];
      state.extras=[...state.extras,{id,model,a,b}]; selected=id;
    }
    shoot=false;draw();
  }
  // Integration point for a real pose tracker. No camera motion is simulated here.
  // Tracker dispatches an event only after identifying which physical block moved.
  window.addEventListener('sceneblocks:block-shaken',e=>{
    if(!physicalMode||!pendingModel||e.detail?.blockId==null)return;
    const {blockId,a,b}=e.detail,id='block-'+encodeURIComponent(String(blockId)).replaceAll('%','_');
    const existing=state.extras.find(o=>o.id===id);
    if(existing)state.extras=state.extras.map(o=>o.id===id?{...o,model:pendingModel}:o);
    else state.extras=[...state.extras,{id,model:pendingModel,a:Number.isFinite(a)?a:440,b:Number.isFinite(b)?b:335}];
    selected=id;physicalMode=false;pendingModel=null;shoot=false;draw();
  });
  const palette={rocket:'moon',astronaut:'moon',satellite:'moon',rover:'moon',planet:'moon',car:'sea',sub:'sea',dino:'forest'};
  function thumbnail(m,t=0){return svg(320,250,MODELS[m][1](160,223,.85,t),palette[m]||'moon')}
  function makeGrid(){
    const grid=q('models'), term=query.trim().toLowerCase();
    const entries=Object.entries(MODELS).filter(([id,m])=>(category==='全部'||m[3]===category)&&(!term||(id+' '+m[0]+' '+m[3]).toLowerCase().includes(term)));
    grid.replaceChildren();
    if(!entries.length){const p=document.createElement('p');p.className='asset-empty';p.textContent='暂时没有匹配的素材';grid.append(p);return}
    entries.forEach(([id,m])=>{
      const b=document.createElement('button');b.className='asset-card';b.dataset.m=id;b.type='button';
      b.innerHTML='<span class="asset-thumb">'+thumbnail(id)+'</span><span class="asset-name">'+m[0]+'</span>';
      const thumb=b.querySelector('.asset-thumb');
      let raf=0,start=0;
      function animate(now){if(!b.isConnected||drawer.hidden)return;if(!start)start=now;thumb.innerHTML=thumbnail(id,Math.sin((now-start)/500)*35);raf=requestAnimationFrame(animate)}
      b.addEventListener('pointerenter',()=>{if(!matchMedia('(prefers-reduced-motion: reduce)').matches){start=0;raf=requestAnimationFrame(animate)}});
      b.addEventListener('pointerleave',()=>{cancelAnimationFrame(raf);raf=0;thumb.innerHTML=thumbnail(id)});
      b.addEventListener('click',()=>{cancelAnimationFrame(raf);thumb.innerHTML=thumbnail(id);applyModel(id)});
      grid.append(b);
    });
    updateContext();
  }
  function renderBuiltins(){
    content.innerHTML='<input id="assetSearch" type="search" aria-label="搜索模型" placeholder="搜索模型…"><div class="asset-library"><div id="assetCategories"></div><div id="models"></div></div>';
    const search=q('assetSearch');search.value=query;search.oninput=()=>{query=search.value;makeGrid()};
    const filters=q('assetCategories');
    categories.forEach((c,i)=>{const b=document.createElement('button');b.innerHTML='<span class="category-icon">'+ic(['cube','rocket','dino','cube','leaf','cube','moon'][i])+'</span><span>'+c+'</span>';b.classList.toggle('on',c===category);b.onclick=()=>{category=c;filters.querySelectorAll('button').forEach(el=>el.classList.toggle('on',el===b));makeGrid()};filters.append(b)});
    makeGrid();
  }
  function importFile(file){
    if(!file||!/\.(glb|gltf)$/i.test(file.name))return false;
    const url=URL.createObjectURL(file);fileUrls.push(url);files.push({name:file.name,url});return true;
  }
  function renderFileList(){
    const list=q('assetFiles');if(!list)return;list.replaceChildren();
    files.forEach(f=>{const row=document.createElement('div');row.className='asset-file';const name=document.createElement('span');name.textContent=f.name;const a=document.createElement('a');a.href=f.url;a.download=f.name;a.textContent='下载';row.append(name,a);list.append(row)});
    if(!files.length){const empty=document.createElement('p');empty.className='asset-empty';empty.textContent='还没有自定义素材';list.append(empty)}
  }
  function addFile(name,url){files.push({name,url});tab=1;render()}
  function renderFiles(){
    content.innerHTML='<div class="asset-drop-console"><capsule-dropzone id="assetDropzone" height="400" grid borderless title="拖入 GLB 或 GLTF 素材"></capsule-dropzone><p class="asset-note">拖入自己的模型，或把演示文件投进玻璃舱试试手感。</p></div><div class="asset-upload-fallback"><button class="asset-action" id="uploadAsset">选择 GLB / GLTF</button><input type="file" id="assetFileInput" accept=".glb,.gltf" hidden multiple></div><p id="assetUploadStatus" class="asset-note" role="status"></p><p class="asset-note">当前原型使用 SVG 场景，文件可导入和下载，接入真实 3D 渲染后才能放置。</p><div id="assetFiles"></div>';
    const dropzone=q('assetDropzone'),uploadStatus=q('assetUploadStatus');
    dropzone.addEventListener('drop',e=>{
      const file=e.detail?.file;
      if(!file){uploadStatus.textContent='演示文件不会加入仓库，请拖入自己的 GLB / GLTF 文件。';return}
      if(!importFile(file)){uploadStatus.textContent='仅支持 GLB / GLTF 文件，请重新选择。';return}
      uploadStatus.textContent='已导入 '+file.name;renderFileList();
    });
    q('uploadAsset').onclick=()=>q('assetFileInput').click();
    q('assetFileInput').onchange=e=>{
      let count=0;for(const file of e.target.files){if(importFile(file))count++}
      uploadStatus.textContent=count?'已导入 '+count+' 个模型文件。':'没有可导入的 GLB / GLTF 文件。';
      dropzone.reset?.();renderFileList();e.target.value='';
    };
    renderFileList();
  }
  let aiPrompt='',endpoint='';
  function renderAI(){
    content.innerHTML='<textarea id="assetPrompt" aria-label="描述模型" placeholder="例如：一只戴帽子的圆滚滚小恐龙"></textarea><details><summary class="asset-note">AI 服务设置</summary><input id="assetEndpoint" type="url" aria-label="模型生成接口地址" placeholder="https://…/api/model"></details><button class="asset-action" id="generateAsset">生成模型</button><p id="assetStatus" class="asset-note" role="status">需要接入文字生成 3D 的后端服务。</p>';
    q('assetPrompt').value=aiPrompt;q('assetEndpoint').value=endpoint;q('generateAsset').disabled=busy;
    q('assetPrompt').oninput=e=>aiPrompt=e.target.value;q('assetEndpoint').oninput=e=>endpoint=e.target.value;
    q('generateAsset').onclick=async()=>{
      const status=q('assetStatus'),button=q('generateAsset');
      if(!aiPrompt.trim()){status.textContent='请先描述模型。';return}
      let target;try{target=new URL(endpoint.trim());if(!['https:','http:'].includes(target.protocol))throw Error()}catch{status.textContent='请先在 AI 服务设置中填写有效接口地址。';return}
      busy=true;button.disabled=true;status.textContent='正在生成模型…';
      try{
        const res=await fetch(target,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({prompt:aiPrompt.trim(),format:'glb'}),signal:AbortSignal.timeout(240000)});
        if(!res.ok)throw Error('HTTP '+res.status);
        const data=await res.json();if(!data.model_url)throw Error('接口未返回 model_url');
        const url=new URL(data.model_url,target);if(!['http:','https:'].includes(url.protocol))throw Error('不支持的模型链接');
        addFile('AI 模型 '+(files.length+1)+'.glb',url.href);
      }catch(e){status.textContent='生成失败：'+e.message}
      finally{busy=false;button.disabled=false;if(q('generateAsset'))q('generateAsset').disabled=false}
    };
  }
  function render(){
    tabs.replaceChildren();
    tabList.forEach((t,i)=>{const b=document.createElement('button');b.textContent=t;b.setAttribute('role','tab');b.setAttribute('aria-selected',String(i===tab));b.classList.toggle('on',i===tab);b.onclick=()=>{tab=i;render()};tabs.append(b)});
    if(tab===0)renderBuiltins();else if(tab===1)renderFiles();else renderAI();
    updateContext();
  }
  window.addEventListener('pagehide',()=>fileUrls.forEach(URL.revokeObjectURL));
  setOpen(matchMedia('(min-width: 851px)').matches);
})();