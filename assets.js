(() => {
  'use strict';
  const q=id=>document.getElementById(id), drawer=q('assetDrawer'), launcher=q('openAssets'), tabs=q('assetTabs'), content=q('assetContent');
  const categories=['全部','已收藏','交通工具','动物','人物','自然植物','建筑','其他道具','导入文件'];
  const tabList=[[1,'我的素材'],[2,'AI创作'],[0,'趣味玩法'],[3,'我的创意']];
  const STL_ASSETS=[
    {id:'planet_stl',name:'星球',cat:'其他道具',thumb:'assets/models/星球.png'},
    {id:'ship_stl',name:'飞船',cat:'交通工具',thumb:'assets/models/飞船.png'},
    {id:'space_station',name:'太空站',cat:'建筑',thumb:'assets/models/太空站.png'},
    {id:'car',name:'小汽车',cat:'交通工具',thumb:'assets/models/小汽车.png'},
    {id:'dino',name:'恐龙',cat:'动物',thumb:'assets/models/恐龙.png'},
    {id:'mushroom',name:'蘑菇',cat:'自然植物',thumb:'assets/models/蘑菇.png'},
  ];
  const stlById=Object.fromEntries(STL_ASSETS.map(a=>[a.id,a]));
  let tab=0, category='全部', query='', assetView='claw', files=[], busy=false;
  const fileUrls=[];
  const collected=new Set();
  try{for(const id of JSON.parse(localStorage.getItem('sceneblocks-collection')||'[]'))if(MODELS[id])collected.add(id)}catch{}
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
  function currentName(){return chosen()?assetNameOf(chosen()):null}
  function updateContext(){
    if(tab!==1)return;
    const name=currentName();
    context.textContent=name?'已选中 '+name+' · 点击素材替换':'点击素材 · 扫描积木完成绑定';
    content.querySelectorAll('[data-m]').forEach(b=>b.classList.toggle('on',b.dataset.m===chosen()));
  }
  window.updateAssetContext=updateContext;
  function applyModel(model){
    if(selected==='primary'){state.model=model}
    else if(selected&&state.extras.some(o=>o.id===selected)){state.extras=state.extras.map(o=>o.id===selected?{...o,model}:o)}
    else {
      const id='virtual-'+(++extraSerial),n=state.extras.length;
      const positions=[[420,305],[640,320],[535,390],[350,375],[715,300]];
      const [a,b]=positions[n%positions.length];
      state.extras=[...state.extras,{id,model,a,b}]; selected=id;
    }
    shoot=false;draw();window.StudioFeedback?.success(q('stage'));
  }
  // Block pairing over the external camera. Success comes only from the recognizer's
  // `sceneblocks:block-scanned` event ({blockId, a?, b?}); nothing is simulated here.
  const SCAN_TIMEOUT=15000;
  let scan=null;
  const scanWatch=new ResizeObserver(()=>placeScan());
  function placeScan(){
    if(!scan)return;const r=q('stage').getBoundingClientRect();
    Object.assign(scan.el.style,{left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px'});
  }
  function stopScanning(){
    if(scan?.state!=='scanning')return;
    clearTimeout(scan.timer);document.dispatchEvent(new CustomEvent('sceneblocks:block-scan-stop'));
  }
  function renderScan(){
    if(!scan)return;
    const {el,state:s}=scan;
    el.dataset.state=s;el.classList.toggle('live',true);
    el.querySelector('.block-scan-placeholder').textContent='正在开启扫描摄像头…';
    el.querySelector('.block-scan-target .asset-thumb').innerHTML=assetThumbHTML(scan.model);
    el.querySelector('.block-scan-target small').textContent=s==='success'?'已配对':'正在配对';
    el.querySelector('.block-scan-target strong').textContent=assetNameOf(scan.model);
    el.querySelector('.block-scan-status').textContent=s==='success'?scan.result:s==='scanning'?'正在扫描，请把积木放进取景框…':s==='timeout'?'未识别到积木，请调整位置后重新扫描':'把积木放到摄像头前，点击开始扫描';
    const start=el.querySelector('[data-act="start"]');
    start.hidden=s==='success';start.disabled=s==='scanning';
    start.textContent=s==='scanning'?'扫描中…':s==='timeout'?'重新扫描':'开始扫描';
    el.querySelector('[data-act="exit"]').textContent=s==='success'?'完成':'退出';
  }
  function openScan(model){
    if(scan){stopScanning();Object.assign(scan,{model,state:'idle'});return renderScan()}
    const el=document.createElement('section');el.id='blockScan';el.className='block-scan';el.setAttribute('aria-label','扫描绑定积木');
    el.innerHTML='<div class="block-scan-camera"><img id="blockScanCamera" src="http://127.0.0.1:8767/preview.mjpg" alt="" style="position:absolute;inset:0;width:100%;height:100%;object-fit:contain"><p class="block-scan-placeholder"></p><span class="block-scan-frame" aria-hidden="true"></span><div class="block-scan-success"><strong>配对成功</strong></div></div><div class="block-scan-bar"><div class="block-scan-target"><span class="asset-thumb"></span><span><small>正在绑定</small><strong></strong></span></div><p class="block-scan-status" role="status"></p><div class="block-scan-size" role="group" aria-label="模型大小"><span>大小</span><button type="button" data-size="small" aria-pressed="false">小</button><button type="button" data-size="medium" aria-pressed="true" class="on">中</button><button type="button" data-size="large" aria-pressed="false">大</button><button type="button" data-size="xlarge" aria-pressed="false">超大</button></div><div class="block-scan-actions"><button type="button" data-act="start"></button><button type="button" data-act="exit"></button></div></div>';
    scan={el,model,state:'idle',timer:0,result:'',size:'medium',cameraWasOn:!!window.SceneCamera?.active};
    el.querySelector('[data-act="start"]').onclick=()=>{
      scan.state='scanning';clearTimeout(scan.timer);
      scan.timer=setTimeout(()=>{if(scan?.state!=='scanning')return;stopScanning();scan.state='timeout';renderScan();window.StudioFeedback?.error(el)},SCAN_TIMEOUT);
      document.dispatchEvent(new CustomEvent('sceneblocks:block-scan-start',{detail:{model:scan.model,size:scan.size}}));
      renderScan();
    };
    el.querySelector('[data-act="exit"]').onclick=closeScan;
    el.querySelectorAll('[data-size]').forEach(b=>{b.onclick=()=>{if(!scan||scan.state==='success')return;scan.size=b.dataset.size;el.querySelectorAll('[data-size]').forEach(x=>{const on=x.dataset.size===scan.size;x.classList.toggle('on',on);x.setAttribute('aria-pressed',String(on))});document.dispatchEvent(new CustomEvent('sceneblocks:block-scan-size',{detail:{size:scan.size}}));}});
    document.body.append(el);placeScan();addEventListener('resize',placeScan);scanWatch.observe(q('stage'));
    renderScan();
  }
  function closeScan(){
    if(!scan)return;stopScanning();
    const {el}=scan;scan=null;
    el.remove();removeEventListener('resize',placeScan);scanWatch.disconnect();
  }
  window.addEventListener('sceneblocks:block-scanned',e=>{
    if(scan?.state!=='scanning'||e.detail?.blockId==null)return;
    const {blockId,a,b}=e.detail,id='block-'+encodeURIComponent(String(blockId)).replaceAll('%','_'),model=scan.model;
    const previous=state.extras.find(o=>o.id===id)?.model;
    if(previous)state.extras=state.extras.map(o=>o.id===id?{...o,model}:o);
    else state.extras=[...state.extras,{id,model,a:Number.isFinite(a)?a:440,b:Number.isFinite(b)?b:335}];
    stopScanning();
    scan.state='success';
    const blockName=e.detail.blockName||('积木 '+blockId);
    scan.result=previous&&previous!==model?blockName+' 从 '+assetNameOf(previous)+' 换成了 '+assetNameOf(model):blockName+' 和 '+assetNameOf(model)+' 配对成功啦！';
    selected=null;shoot=false;draw();renderScan();window.StudioFeedback?.success(scan.el);
  });
  const palette={rocket:'moon',astronaut:'moon',satellite:'moon',rover:'moon',planet:'moon',car:'sea',sub:'sea',dino:'forest'};
  const MODEL_ART={astronaut:1,satellite:1,rover:1,planet:1,rocket:1,car:1,sub:1,dino:1};
  function thumbnail(m,t=0){
    if(MODEL_ART[m])return '<img src="branding/models/'+m+'.png" alt="" draggable="false">';
    return svg(320,250,MODELS[m][1](160,223,.85,t),palette[m]||'moon');
  }
  function assetNameOf(id){
    if(MODELS[id])return MODELS[id][0];
    if(stlById[id])return stlById[id].name;
    const f=files.find(x=>x.id===id||x.url===id); if(f)return f.name||'模型';
    return String(id);
  }
  function assetThumbHTML(id){
    if(MODELS[id])return thumbnail(id);
    if(stlById[id])return '<img alt="" src="'+stlById[id].thumb+'" draggable="false">';
    return '<span class="asset-thumb-fallback">3D</span>';
  }
  function filteredModels(){
    const term=query.trim().toLowerCase();
    return Object.entries(MODELS).filter(([id,m])=>(category==='全部'||(category==='已收藏'?collected.has(id):m[3]===category))&&(!term||(id+' '+m[0]+' '+m[3]).toLowerCase().includes(term)));
  }
  function filteredStl(){
    if(category==='已收藏'||category==='导入文件')return [];
    const term=query.trim().toLowerCase();
    return STL_ASSETS.filter(a=>(category==='全部'||a.cat===category)&&(!term||(a.id+' '+a.name+' '+a.cat).toLowerCase().includes(term)));
  }
  function makeGrid(){
    const grid=q('models'), entries=filteredModels(), stlList=filteredStl();
    grid.replaceChildren();
    if(!entries.length&&!stlList.length){const p=document.createElement('p');p.className='asset-empty';p.textContent='暂时没有匹配的素材';grid.append(p);return}
    entries.forEach(([id,m])=>{
      const b=document.createElement('button');b.className='asset-card';b.dataset.m=id;b.type='button';
      b.innerHTML='<span class="asset-thumb">'+thumbnail(id)+'</span><span class="asset-name">'+m[0]+'</span>';
      const thumb=b.querySelector('.asset-thumb');
      let raf=0,start=0;
      function animate(now){if(!b.isConnected||drawer.hidden)return;if(!start)start=now;thumb.innerHTML=thumbnail(id,Math.sin((now-start)/500)*35);raf=requestAnimationFrame(animate)}
      b.addEventListener('pointerenter',()=>{if(MODEL_ART[id]||matchMedia('(prefers-reduced-motion: reduce)').matches)return;start=0;raf=requestAnimationFrame(animate)});
      b.addEventListener('pointerleave',()=>{cancelAnimationFrame(raf);raf=0;thumb.innerHTML=thumbnail(id)});
      b.addEventListener('click',()=>{cancelAnimationFrame(raf);thumb.innerHTML=thumbnail(id);if(chosen())applyModel(id);else openScan(id)});
      grid.append(b);
    });
    stlList.forEach(a=>{
      const b=document.createElement('button');b.className='asset-card asset-card-stl';b.dataset.m=a.id;b.type='button';
      b.innerHTML='<span class="asset-thumb"><img alt="" src="'+a.thumb+'" draggable="false"></span><span class="asset-name"></span>';
      b.querySelector('.asset-name').textContent=a.name;
      const badge=document.createElement('i');badge.className='asset-badge asset-badge-stl';badge.textContent='3D';
      b.querySelector('.asset-name').append(' ',badge);
      b.addEventListener('click',()=>{if(chosen())applyModel(a.id);else openScan(a.id)});
      grid.append(b);
    });
    updateContext();
  }
  function updateAssetPoolLabel(){
    const label=q('assetPoolLabel');if(label)label.textContent=Object.keys(MODELS).length+' 个可抽取素材'
  }
  const BANK_SIZE=6, BANK_KEY='sceneblocks-card-bank';
  let bank=Array(BANK_SIZE).fill(null);
  try{const saved=JSON.parse(localStorage.getItem(BANK_KEY)||'[]');bank=bank.map((_,i)=>MODELS[saved[i]]?saved[i]:null)}catch{}
  function saveBank(){try{localStorage.setItem(BANK_KEY,JSON.stringify(bank))}catch{}}
  function depositCard(model){
    const i=bank.indexOf(null);if(i<0)return -1;
    bank[i]=model;saveBank();renderBank(i);return i;
  }
  function renderBank(fresh=-1){
    const host=q('assetCardBank');if(!host)return;
    const filled=bank.filter(Boolean).length;
    host.innerHTML='<div class="card-bank-head"><span>卡片银行</span><small>'+filled+' / '+BANK_SIZE+'</small></div><div class="card-bank-slots"></div>';
    const slots=host.querySelector('.card-bank-slots');
    bank.forEach((model,i)=>{
      const card=document.createElement('div');card.className='bank-card'+(model?' filled':'')+(i===fresh?' fresh':'');
      if(!model){card.innerHTML='<span class="bank-card-empty">'+(i+1)+'</span>';slots.append(card);return}
      card.innerHTML='<button type="button" class="bank-card-use" title="放入场景：'+MODELS[model][0]+'"><span class="asset-thumb">'+thumbnail(model)+'</span><span class="bank-card-name">'+MODELS[model][0]+'</span></button><button type="button" class="bank-card-remove" aria-label="取出 '+MODELS[model][0]+'">×</button>';
      card.querySelector('.bank-card-use').onclick=()=>{selected=null;applyModel(model)};
      card.querySelector('.bank-card-remove').onclick=()=>{bank[i]=null;saveBank();renderBank()};
      slots.append(card);
    });
    if(fresh>=0)window.StudioFeedback?.success(slots.children[fresh]);
  }
  function reward(model){
    collected.add(model);try{localStorage.setItem('sceneblocks-collection',JSON.stringify([...collected]))}catch{}
    q('assetReward')?.remove();
    const full=!bank.includes(null);
    const dialog=document.createElement('dialog');dialog.id='assetReward';dialog.className='capsule-dialog asset-reward';
    dialog.innerHTML='<h2>获得素材！</h2><div class="asset-thumb">'+thumbnail(model)+'</div><h3>'+MODELS[model][0]+'</h3><p>已收藏到我的素材</p><div class="capsule-dialog-actions"><button id="rewardDismiss">继续玩</button><button id="rewardBank"'+(full?' disabled':'')+'>'+(full?'卡片已满':'放进卡片')+'</button><button id="rewardPlace">放入场景</button></div>';
    document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove());dialog.showModal();
    q('rewardDismiss').onclick=()=>dialog.close();q('rewardPlace').onclick=()=>{dialog.close();selected=null;applyModel(model)};
    q('rewardBank').onclick=()=>{dialog.close();depositCard(model)};
    window.StudioFeedback?.success(dialog);
  }
  const bankMarkup='<div id="assetCardBank" class="asset-card-bank" aria-label="卡片银行"></div>';
  function renderClaw(){
    const host=q('assetBuiltins');
    host.innerHTML='<div class="asset-claw-console"><capsule-claw id="assetClaw" height="480" grid borderless title="抓取胶囊随机选择素材"></capsule-claw><div class="asset-claw-feedback"><p id="assetPoolLabel" class="asset-note"></p><p id="assetClawStatus" class="asset-note" role="status">抓取胶囊，随机应用当前筛选素材。</p></div>'+bankMarkup+'</div>';
    updateAssetPoolLabel();renderBank();
    q('assetClaw').addEventListener('select',e=>{
      const entries=Object.entries(MODELS);if(!entries.length)return;
      const seed=[...String(e.detail.id||'')].reduce((n,c)=>n+c.charCodeAt(0),Number(e.detail.slot)||0);
      const model=entries[seed%entries.length][0];reward(model);
      q('assetClawStatus').textContent='已获得 '+MODELS[model][0]+'！';
    });
  }
  // Reuse the original Capsule Club 3D machines and their completion events.
  function renderCapsuleGame(mode){
    const host=q('assetBuiltins'), gacha=mode==='gacha';
    const tag=gacha?'capsule-star-pull':'capsule-plunger';
    const instruction=gacha?'点击星星，打开胶囊获得素材。':'按住发射器蓄力，释放后获得素材。';
    host.innerHTML=`<div class="asset-claw-console"><${tag} id="assetGame" height="480" grid borderless title="${instruction}"></${tag}><div class="asset-claw-feedback"><p id="assetPoolLabel" class="asset-note"></p><p id="assetGameStatus" class="asset-note" role="status">${instruction}</p></div>${bankMarkup}</div>`;
    updateAssetPoolLabel();renderBank();
    q('assetGame').addEventListener(gacha?'pull':'launch',()=>{
      const entries=Object.entries(MODELS), status=q('assetGameStatus');
      if(!entries.length){status.textContent='当前筛选没有素材，请调整搜索或分类。';return}
      const [id,model]=entries[Math.floor(Math.random()*entries.length)];
      reward(id);
      status.textContent='已获得 '+model[0]+'！';
      window.StudioFeedback?.success(status);
    });
  }
  function renderBuiltins(){
    document.body.classList.toggle('assets-claw',assetView!=='list');
    content.innerHTML='<div class="asset-browse-controls"><div class="asset-view-switch game-switch" aria-label="趣味玩法"><button id="assetClawMode" type="button">抓娃娃机</button><button id="assetGachaMode" type="button">扭蛋机</button><button id="assetPlungerMode" type="button">弹珠机</button></div></div><div class="asset-library game-library"><div id="assetBuiltins"></div></div>';
    for(const [mode,id] of [['claw','assetClawMode'],['gacha','assetGachaMode'],['plunger','assetPlungerMode']]){
      const b=q(id);b.classList.toggle('on',assetView===mode);b.setAttribute('aria-pressed',String(assetView===mode));b.onclick=()=>{assetView=mode;renderBuiltins();q(id).focus()};
    }
    if(assetView==='claw')renderClaw();else renderCapsuleGame(assetView);
  }
  function renderMine(){
    content.innerHTML='<input id="assetSearch" type="search" aria-label="搜索模型" placeholder="搜索模型…"><div class="asset-library"><div id="assetCategories"></div><div id="assetBuiltins"></div></div>';
    const search=q('assetSearch');search.value=query;search.hidden=category==='导入文件';search.oninput=()=>{query=search.value;makeGrid()};
    const filters=q('assetCategories');
    const categoryArt=['all','collected','vehicle','animal','person','plant','building','prop','import'];
    categories.forEach((c,i)=>{const b=document.createElement('button');b.innerHTML='<span class="category-icon"><img src="branding/categories/'+categoryArt[i]+'.png" alt="" draggable="false"></span><span>'+c+'</span>';b.classList.toggle('on',c===category);b.onclick=()=>{category=c;renderMine()};filters.append(b)});
    if(category==='导入文件')renderFiles(q('assetBuiltins'));else{q('assetBuiltins').innerHTML='<div id="models"></div>';makeGrid()}
    updateContext();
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
  function renderFiles(host){
    host.innerHTML='<div class="asset-drop-console"><capsule-dropzone id="assetDropzone" height="400" grid borderless title="拖入 GLB 或 GLTF 素材"></capsule-dropzone><p class="asset-note">拖入自己的模型，或把演示文件投进玻璃舱试试手感。</p></div><div class="asset-upload-fallback"><button class="asset-action" id="uploadAsset">选择 GLB / GLTF</button><input type="file" id="assetFileInput" accept=".glb,.gltf" hidden multiple></div><p id="assetUploadStatus" class="asset-note" role="status"></p><p class="asset-note">当前原型使用 SVG 场景，文件可导入和下载，接入真实 3D 渲染后才能放置。</p><div id="assetFiles"></div>';
    const dropzone=q('assetDropzone'),uploadStatus=q('assetUploadStatus');
    dropzone.addEventListener('drop',e=>{
      const file=e.detail?.file;
      if(!file){uploadStatus.textContent='演示文件不会加入灵感库，请拖入自己的 GLB / GLTF 文件。';window.StudioFeedback?.pending(uploadStatus);return}
      if(!importFile(file)){uploadStatus.textContent='仅支持 GLB / GLTF 文件，请重新选择。';window.StudioFeedback?.error(uploadStatus);return}
      uploadStatus.textContent='已导入 '+file.name;renderFileList();window.StudioFeedback?.success(uploadStatus);
    });
    q('uploadAsset').onclick=()=>q('assetFileInput').click();
    q('assetFileInput').onchange=e=>{
      let count=0;for(const file of e.target.files){if(importFile(file))count++}
      uploadStatus.textContent=count?'已导入 '+count+' 个模型文件。':'没有可导入的 GLB / GLTF 文件。';window.StudioFeedback?.[count?'success':'error'](uploadStatus);
      dropzone.reset?.();renderFileList();e.target.value='';
    };
    renderFileList();
  }
  const MODEL_ENDPOINT=window.SCENEBLOCKS_MODEL_ENDPOINT||(location.port==='8810'?'http://127.0.0.1:8800/api/model':'/api/model');
  let aiPrompt='',aiStatus='说出或写下你想要的模型，然后点击生成。',generated=null;
  function loadModelViewer(){
    if(customElements.get('model-viewer'))return Promise.resolve();
    return new Promise((resolve,reject)=>{const s=document.createElement('script');s.type='module';s.src='https://cdn.jsdelivr.net/npm/@google/model-viewer@3.5.0/dist/model-viewer.min.js';s.onload=resolve;s.onerror=()=>reject(Error('模型预览组件加载失败'));document.head.append(s)});
  }
  function renderPreview(){
    const stage=q('aiPreview');if(!stage)return;
    stage.classList.toggle('busy',busy);
    if(busy){stage.innerHTML='<p class="asset-note">正在生成模型…</p>';return}
    if(!generated){stage.innerHTML='<p class="asset-note">生成的模型会显示在这里</p>';return}
    loadModelViewer().then(()=>{
      if(!q('aiPreview')||busy)return;
      const viewer=document.createElement('model-viewer');viewer.setAttribute('src',generated.url);viewer.setAttribute('alt',generated.name);
      viewer.setAttribute('camera-controls','');viewer.setAttribute('auto-rotate','');viewer.setAttribute('shadow-intensity','1');
      q('aiPreview').replaceChildren(viewer);
    }).catch(e=>{q('aiPreview').innerHTML='<p class="asset-note">'+e.message+'</p>'});
  }
  function renderResultActions(){
    const add=q('addGenerated'),retry=q('retryGenerate');if(!add)return;
    const saved=!!generated&&files.includes(generated);
    add.disabled=busy||!generated||saved;add.textContent=saved?'已添加至素材库':'添加至素材库';
    retry.disabled=busy;
  }
  function renderAI(){
    content.innerHTML='<div id="aiWorkspace"><div class="ai-prompt"><textarea id="assetPrompt" aria-label="描述模型" placeholder="例如：一只戴帽子的圆滚滚小恐龙"></textarea><button id="assetVoice" class="asset-action" type="button">语音描述</button></div><button class="asset-action ai-generate" id="generateAsset" type="button">点击生成</button><p id="assetStatus" class="asset-note" role="status"></p><div id="aiPreview" class="ai-preview"></div><div id="aiResultActions" class="ai-result-actions"><button id="addGenerated" class="asset-action" type="button">添加至素材库</button><button id="retryGenerate" class="asset-action" type="button">再试一次</button></div></div>';
    const prompt=q('assetPrompt'),status=q('assetStatus'),button=q('generateAsset');
    prompt.value=aiPrompt;status.textContent=aiStatus;button.disabled=busy;
    prompt.oninput=()=>aiPrompt=prompt.value;
    q('assetVoice').onclick=()=>dictate(prompt,status);
    const setStatus=text=>{aiStatus=text;if(q('assetStatus'))q('assetStatus').textContent=text};
    q('addGenerated').onclick=()=>{
      if(!generated||files.includes(generated))return;
      files.push(generated);setStatus('已添加到「我的素材 · 导入文件」。');renderResultActions();window.StudioFeedback?.success(q('aiResultActions'));
    };
    q('retryGenerate').onclick=()=>button.click();
    button.onclick=async()=>{
      if(!aiPrompt.trim()){setStatus('请先用语音或文字描述模型。');window.StudioFeedback?.error(q('assetStatus'));return}
      busy=true;button.disabled=true;setStatus('正在生成模型…');renderPreview();renderResultActions();
      try{
        const target=new URL(MODEL_ENDPOINT,location.href);
        const res=await fetch(target,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({prompt:aiPrompt.trim(),format:'glb'}),signal:AbortSignal.timeout(240000)});
        if(!res.ok)throw Error('HTTP '+res.status);
        const data=await res.json();if(!data.model_url)throw Error('接口未返回 model_url');
        const url=new URL(data.model_url,target);if(!['http:','https:','blob:'].includes(url.protocol))throw Error('不支持的模型链接');
        generated={name:'AI 模型 '+(files.length+1)+'.glb',url:url.href};
        setStatus('生成完成，喜欢就添加至素材库吧。');window.StudioFeedback?.success(q('aiPreview'));
      }catch(e){setStatus('生成失败：'+e.message);window.StudioFeedback?.error(q('assetStatus'))}
      finally{busy=false;if(q('generateAsset'))q('generateAsset').disabled=false;renderPreview();renderResultActions()}
    };
    renderPreview();renderResultActions();
  }
  function dictate(input,status){
    const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
    if(!Speech){status.textContent='当前浏览器不支持语音识别，请手动输入。';return}
    const recognition=new Speech();recognition.lang='zh-CN';recognition.onstart=()=>status.textContent='正在聆听…';
    recognition.onresult=e=>{input.value+=(input.value?' ':'')+e.results[0][0].transcript;input.dispatchEvent(new Event('input'));status.textContent='语音输入完成。'};
    recognition.onerror=()=>status.textContent='语音识别失败，请检查麦克风权限或手动输入。';
    try{recognition.start()}catch{status.textContent='无法启动语音识别。'}
  }
  const CREATION_KEY='sceneblocks-creations';
  let creations=[], screening=null;
  const stageWatch=new ResizeObserver(()=>placeScreen());
  try{creations=JSON.parse(localStorage.getItem(CREATION_KEY)||'[]').filter(c=>/^https?:/.test(c?.url))}catch{}
  function saveCreations(){try{localStorage.setItem(CREATION_KEY,JSON.stringify(creations.filter(c=>/^https?:/.test(c.url))))}catch{}}
  document.addEventListener('sceneblocks:video-generated',e=>{
    const {url,prompt}=e.detail||{};if(!url||creations.some(c=>c.url===url))return;
    creations.unshift({url,title:(prompt||'').trim().slice(0,24)||'AI 视频 '+(creations.length+1),at:Date.now()});
    saveCreations();if(tab===3&&!drawer.hidden)renderCreations();
  });
  function placeScreen(){
    if(!screening)return;const r=q('stage').getBoundingClientRect();
    Object.assign(screening.style,{left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px'});
  }
  function closeScreen(){
    if(!screening)return;screening.querySelector('video')?.pause();screening.remove();screening=null;
    removeEventListener('resize',placeScreen);stageWatch.disconnect();content.querySelectorAll('.creation-card').forEach(c=>c.classList.remove('on'));
  }
  function projectVideo(item){
    closeScreen();
    screening=document.createElement('div');screening.id='stageScreen';screening.className='stage-screen';
    screening.innerHTML='<video controls autoplay playsinline></video><div class="stage-screen-bar"><span></span><button type="button">返回场景</button></div>';
    const video=screening.querySelector('video');video.src=item.url;
    screening.querySelector('span').textContent=item.title;
    screening.querySelector('button').onclick=closeScreen;
    document.body.append(screening);placeScreen();addEventListener('resize',placeScreen);stageWatch.observe(q('stage'));
    content.querySelectorAll('.creation-card').forEach(c=>c.classList.toggle('on',c.dataset.url===item.url));
    window.StudioFeedback?.success(screening);
  }
  function renderCreations(){
    content.innerHTML='<div id="creationList" class="creation-list"></div>';
    const list=q('creationList');
    if(!creations.length){list.innerHTML='<p class="asset-empty creation-empty">还没有作品<br><small>生成好的 AI 视频会出现在这里，点击即可投到右侧大场景播放。</small></p>';return}
    creations.forEach(item=>{
      const card=document.createElement('div');card.className='creation-card';card.dataset.url=item.url;
      card.classList.toggle('on',screening?.querySelector('video')?.src===item.url);
      card.innerHTML='<button type="button" class="creation-play"><span class="creation-thumb"><video muted playsinline preload="metadata"></video><i aria-hidden="true">▶</i></span><span class="creation-title"></span></button><button type="button" class="creation-remove" aria-label="删除作品">×</button>';
      const thumb=card.querySelector('video');thumb.src=item.url+'#t=0.5';
      card.querySelector('.creation-title').textContent=item.title;
      const play=card.querySelector('.creation-play');
      play.addEventListener('pointerenter',()=>thumb.play().catch(()=>{}));
      play.addEventListener('pointerleave',()=>{thumb.pause();thumb.currentTime=.5});
      play.onclick=()=>projectVideo(item);
      card.querySelector('.creation-remove').onclick=()=>{
        if(screening?.querySelector('video')?.src===item.url)closeScreen();
        creations=creations.filter(c=>c!==item);saveCreations();renderCreations();
      };
      list.append(card);
    });
  }
  function render(){

    document.body.classList.toggle('assets-claw',tab===0&&assetView!=='list');
    tabs.replaceChildren();
    tabList.forEach(([i,t])=>{const b=document.createElement('button');b.textContent=t;b.setAttribute('role','tab');b.setAttribute('aria-selected',String(i===tab));b.classList.toggle('on',i===tab);b.onclick=()=>{tab=i;render()};tabs.append(b)});
    context.hidden=tab!==1;
    content.hidden=false;
    if(tab===0)renderBuiltins();else if(tab===1)renderMine();else if(tab===3)renderCreations();else renderAI();
    updateContext();
  }
  window.addEventListener('pagehide',()=>fileUrls.forEach(URL.revokeObjectURL));
  drawer.after(q('sceneLibrary'));
  setOpen(matchMedia('(min-width: 851px)').matches);
})();
