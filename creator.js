(() => {
  'use strict';
  const mic = '<svg class="ic" viewBox="0 0 24 24"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M9 22h6"/></svg>';
  const sparkle = '<svg class="ic" viewBox="0 0 24 24"><path d="M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5L12 2zM20 2v4M18 4h4"/></svg>';
  document.body.insertAdjacentHTML('beforeend', `
    <div class="g create-tools"><button class="voice-toggle" id="openVoice" title="语音输入" aria-label="语音输入">${mic}</button><button class="create-video" id="openCreator">${sparkle} 生成 AI 视频</button></div>
    <dialog id="creator" aria-labelledby="creatorTitle">
      <div class="creator-head"><div><span class="creator-eyebrow">CAPSULE SCREENING ROOM</span><h2 id="creatorTitle">AI 视频创作</h2><p>把搭好的分镜，发射成一段小故事。</p></div><button id="closeCreator" aria-label="关闭">✕</button></div>
      <div class="creator-section-title"><span>01</span><strong>故事灵感</strong><small>先说清楚，再开拍</small></div>
      <label class="creator-label" for="videoPrompt">你想拍什么故事？</label>
      <div class="creator-input">
        <textarea id="videoPrompt" placeholder="例如：小火箭从月球升空，镜头缓缓拉远，星空闪闪发光。"></textarea>
        <button class="creator-voice" id="dictate">${mic}<span>语音描述</span></button>
      </div>
      <details class="creator-config">
        <summary><span>02</span> 分镜与生成设置</summary>
        <label class="creator-label" for="creatorReferences">参考分镜 <span id="referenceCount"></span></label>
        <div id="creatorReferences" class="creator-references"></div>
        <div class="creator-options">
          <label><span class="creator-label">视频比例</span><select id="videoRatio"><option>16:9</option><option>9:16</option><option>1:1</option></select></label>
          <label><span class="creator-label">视频时长</span><select id="videoDuration"><option value="5">5 秒</option><option value="10">10 秒</option></select></label>
        </div>
        <label class="creator-label" for="videoEndpoint">生成接口地址</label>
        <input id="videoEndpoint" type="url" placeholder="https://.../api/video">
        <p>填写项目后端的生成接口（不是模型 API 密钥）。接口未连接时可以导出生成素材。</p>
        <button id="exportRequest">导出生成素材</button>
      </details>
      <div class="creator-status" role="status" aria-live="polite" id="creatorStatus"></div>
      <div class="creator-output" id="creatorOutput"></div>
      <section class="launch-console" id="launchConsole" aria-labelledby="launchTitle">
        <div class="creator-section-title"><span>03</span><strong id="launchTitle">发射生成</strong><small>拉动粉色旋钮，松开提交</small></div>
        <capsule-plunger id="videoLauncher" height="360" grid borderless title="拉动弹簧生成 AI 视频"></capsule-plunger>
        <p class="launch-note">发射力度只影响动画，不改变生成结果。组件音效默认开启。</p>
      </section>
      <section class="creator-loader" id="creatorLoader" aria-label="AI 视频生成中" hidden>
        <capsule-loader id="videoLoader" height="360" grid borderless title="AI 视频生成任务进行中"></capsule-loader>
        <p>胶囊动画仅表示任务进行中，实际完成时间由生成接口决定。</p>
      </section>
      <div class="creator-actions"><button class="creator-submit" id="generateVideo">${sparkle} 普通按钮生成</button></div>
    </dialog>`);
  const dialog = document.querySelector('#creator');
  const q = id => document.getElementById(id);
  const prompt = q('videoPrompt'), status = q('creatorStatus'), endpoint = q('videoEndpoint'), voice = q('dictate'), generate = q('generateVideo'), output = q('creatorOutput');
  const launcher = q('videoLauncher'), loader = q('videoLoader'), launchConsole = q('launchConsole'), loaderConsole = q('creatorLoader');
  let references = [], recognizer = null, busy = false, controller = null;
  function setBusy(next) {
    busy = next;
    generate.disabled = next;
    launchConsole.hidden = next;
    loaderConsole.hidden = !next;
    if (next) loader.reload?.();
  }
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const setStatus = (message, tone = '') => { status.textContent = message; status.dataset.tone = tone; if (tone === 'success' || tone === 'error') window.StudioFeedback?.[tone](status); };
  const setListening = listening => { voice.classList.toggle('listening', listening); voice.querySelector('span').textContent = listening ? '停止录音' : '语音描述'; };
  function refreshReferences() {
    references = (shots.length ? shots : [state]).map(s => ({...s}));
    q('referenceCount').textContent = `· ${references.length} 个${shots.length ? '' : '（当前机位）'}`;
    q('creatorReferences').innerHTML = references.map((s,i) => `<div class="creator-reference"><b>${String(i+1).padStart(2,'0')}</b>${preview(s)}</div>`).join('');
  }
  function openCreator(startVoice = false) {
    refreshReferences();
    if (!dialog.open) dialog.showModal();
    if (!SpeechRecognition) setStatus('当前浏览器不支持实时语音识别，可以手动输入。');
    else if (!busy && !output.firstChild) setStatus(endpoint.value.trim() ? '' : 'AI 服务尚未连接，可在「更多设置」中填写生成接口地址。');
    if (startVoice) startDictation();
  }
  function startDictation() {
    if (!SpeechRecognition) { setStatus('当前浏览器不支持语音识别，请使用 Chrome / Edge 或手动输入。','error'); prompt.focus(); return; }
    if (recognizer) { recognizer.stop(); return; }
    const current = new SpeechRecognition();
    recognizer = current;
    current.lang = 'zh-CN'; current.continuous = true; current.interimResults = true;
    const before = prompt.value.trim();
    current.onstart = () => { setListening(true); setStatus('正在听，请描述你想拍摄的故事。'); };
    current.onresult = e => {
      let words = '';
      for (let i=0;i<e.results.length;i++) words += e.results[i][0].transcript;
      prompt.value = [before,words].filter(Boolean).join(' ');
    };
    current.onerror = e => {
      const messages = {'not-allowed':'麦克风未获授权，请打开浏览器麦克风权限。','audio-capture':'未找到可用的麦克风。','network':'语音识别服务暂时不可用，请检查网络或手动输入。','no-speech':'没有听到语音，请重试。'};
      if (e.error !== 'aborted') setStatus(messages[e.error] || `语音识别失败：${e.error}`,'error');
    };
    current.onend = () => {
      if (recognizer === current) recognizer = null;
      setListening(false);
      if (status.dataset.tone !== 'error') setStatus(prompt.value.trim() ? '语音输入结束，可以继续编辑。' : '语音输入结束。');
    };
    try { current.start(); } catch(e) { recognizer = null; setListening(false); setStatus(`无法启动麦克风：${e.message}`,'error'); }
  }
  function makeRequest() {
    return {version:1, prompt:prompt.value.trim(), aspect_ratio:q('videoRatio').value, duration_seconds:Number(q('videoDuration').value), references: references.map((s,i)=>({index:i+1, scene:s.scene, white_model:s.white, camera:{x:s.x,y:s.y}, character:{x:s.a,y:s.b,model:s.model}, extra_objects:s.extras||[], image_svg:preview(s)}))};
  }
  function downloadRequest() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(makeRequest(),null,2)], {type:'application/json'}));
    const a = document.createElement('a'); a.href=url; a.download='sceneblocks-video-request.json'; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
    setStatus('生成素材已导出（包含故事描述、分镜图片与机位数据）。','success');
  }
  async function submitVideo() {
    if (busy) return;
    if (!prompt.value.trim()) { setStatus('请先输入或说出故事描述。','error'); prompt.focus(); return; }
    if (!endpoint.value.trim()) { setStatus('尚未接入 AI 视频服务，请在「更多设置」中填写生成接口地址。','error'); return; }
    let url;
    try { url = new URL(endpoint.value.trim(), location.href); if (!['https:','http:'].includes(url.protocol)) throw new Error(); } catch { setStatus('请输入有效的 HTTP 或 HTTPS 接口地址。','error'); return; }
    setBusy(true); output.replaceChildren(); controller = new AbortController();
    const timeout = setTimeout(()=>controller?.abort(), 240000);
    setStatus('已向 AI 服务提交生成请求，正在等待结果。');
    try {
      const response = await fetch(url, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(makeRequest()),signal:controller.signal});
      if (!response.ok) throw new Error(`服务返回 HTTP ${response.status}`);
      const result = await response.json();
      if (!result.video_url) throw new Error(result.error || '接口未返回 video_url');
      const videoURL = new URL(result.video_url,url); if (!['https:','http:'].includes(videoURL.protocol)) throw new Error('视频链接协议不受支持');
      const video = document.createElement('video'); video.controls=true; video.playsInline=true; video.src=videoURL.href;
      video.addEventListener('error',()=>setStatus('服务返回了视频链接，但浏览器未能播放。','error'));
      const link = document.createElement('a'); link.href=videoURL.href; link.target='_blank'; link.rel='noopener'; link.textContent='打开视频文件';
      output.append(video,link); setStatus('AI 服务已返回视频。','success');
    } catch (error) { setStatus(error.name==='AbortError'?'生成请求已取消或超时。':`生成失败：${error.message}`,'error'); }
    finally { clearTimeout(timeout); setBusy(false); controller=null; }
  }
  q('openCreator').onclick = () => openCreator();
  q('openVoice').onclick = () => openCreator(true);
  q('closeCreator').onclick = () => dialog.close();
  voice.onclick = startDictation;
  q('exportRequest').onclick = downloadRequest;
  generate.onclick = submitVideo;
  launcher.addEventListener('launch', submitVideo);
  loader.addEventListener('complete', () => { if (busy) loader.reload(); });
  dialog.addEventListener('close',()=>{ if(recognizer) recognizer.abort(); if(controller) controller.abort(); });
  // The camera's existing global Space shortcut must not intercept textarea input.
  dialog.addEventListener('keydown',e=>e.stopPropagation());
})();
