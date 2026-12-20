(() => {
  'use strict';
  const mic = '<svg class="ic" viewBox="0 0 24 24"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M9 22h6"/></svg>';
  const sparkle = '<svg class="ic" viewBox="0 0 24 24"><path d="M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5L12 2zM20 2v4M18 4h4"/></svg>';
  document.body.insertAdjacentHTML('beforeend', `
    <dialog id="creator" aria-labelledby="creatorTitle">
      <div class="creator-head"><div><span class="creator-eyebrow">CAPSULE SCREENING ROOM</span><h2 id="creatorTitle">AI 视频创作</h2></div><button id="closeCreator" aria-label="关闭">✕</button></div>
      <section id="recordingSummary" aria-label="本次录制">
        <strong>本次录制</strong><span id="recordingSource"></span><span id="recordingDuration"></span>
        <p id="recordingInputStatus" role="status"></p>
        <video id="recordingPreview" controls playsinline hidden></video>
      </section>
      <div class="creator-section-title"><span>01</span><strong>故事灵感</strong><small>先说清楚，再开拍</small></div>
      <label class="creator-label" for="videoPrompt">你想拍什么故事？</label>
      <div class="creator-input">
        <textarea id="videoPrompt" placeholder="例如：小火箭从月球升空，镜头缓缓拉远，星空闪闪发光。"></textarea>
        <button class="creator-voice" id="dictate">${mic}<span>语音描述</span></button>
      </div>
      <details class="creator-config">
        <summary><span>02</span> 生成设置</summary>
        <div class="creator-options">
          <label><span class="creator-label">视频比例</span><select id="videoRatio"><option>16:9</option><option>9:16</option><option>1:1</option></select></label>
          <label><span class="creator-label">视频时长</span><select id="videoDuration"><option value="5">5 秒</option><option value="10">10 秒</option></select></label>
        </div>
        <label class="creator-label" for="videoEndpoint">生成接口地址</label>
        <input id="videoEndpoint" type="url" placeholder="https://.../api/video">
        <p>填写项目后端的生成接口（不是模型 API 密钥）。接口未连接时可以导出生成素材。</p>
        <button id="exportRequest">导出生成素材</button>
      </details>
      <div class="creator-submit-area">
        <div class="creator-actions"><button class="creator-submit" id="generateVideo">${sparkle}<span>生成视频</span></button></div>
        <div class="creator-progress" id="creatorProgress" role="progressbar" aria-label="正在生成视频" hidden>
          <span class="creator-progress-track" aria-hidden="true"><span class="creator-progress-capsule"></span></span>
        </div>
        <div class="creator-status" role="status" aria-live="polite" id="creatorStatus"></div>
      </div>
      <div class="creator-output" id="creatorOutput"></div>
    </dialog>`);
  const dialog = document.querySelector('#creator');
  const q = id => document.getElementById(id);
  const prompt = q('videoPrompt'), status = q('creatorStatus'), endpoint = q('videoEndpoint'), voice = q('dictate'), generate = q('generateVideo'), output = q('creatorOutput');
  const progress = q('creatorProgress');
  let recording = null, recognizer = null, busy = false, controller = null;
  function setBusy(next) {
    busy = next;
    generate.disabled = next;
    generate.querySelector('span').textContent = next ? '生成中…' : '生成视频';
    progress.hidden = !next;
  }
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const setStatus = (message, tone = '') => { status.textContent = message; status.dataset.tone = tone; if (tone === 'success' || tone === 'error') window.StudioFeedback?.[tone](status); };
  const setListening = listening => { voice.classList.toggle('listening', listening); voice.querySelector('span').textContent = listening ? '停止录音' : '语音描述'; };
  function refreshRecording() {
    q('recordingSource').textContent = recording.source_label;
    q('recordingDuration').textContent = `${recording.duration_seconds.toFixed(1)} 秒`;
    q('recordingInputStatus').textContent = recording.media_url ? '录制素材已就绪' : '录制画面待接入';
    const preview = q('recordingPreview');
    preview.hidden = !recording.media_url;
    if (recording.media_url) preview.src = recording.media_url;
    else preview.removeAttribute('src');
  }
  function openCreator(input) {
    recording = input;
    refreshRecording();
    output.replaceChildren();
    if (!dialog.open) dialog.showModal();
    setStatus(recording.media_url && !endpoint.value.trim() ? 'AI 服务尚未连接，可在「生成设置」中填写接口地址。' : '');
  }
  function cancelDictation() {
    if (!recognizer) return;
    const current = recognizer;
    recognizer = null;
    current.abort();
    setListening(false);
  }
  function startDictation() {
    if (!SpeechRecognition) {
      setStatus('当前浏览器不支持语音识别，可以手动输入。', 'error');
      prompt.focus();
      return;
    }
    if (recognizer) { recognizer.stop(); return; }
    const current = new SpeechRecognition();
    recognizer = current;
    current.lang = 'zh-CN'; current.continuous = true; current.interimResults = true;
    const before = prompt.value.trim();
    setListening(true);
    setStatus('准备录音…');
    current.onstart = () => {
      if (recognizer !== current) return;
      setStatus('正在听，请描述你想拍摄的故事。');
    };
    current.onresult = e => {
      if (recognizer !== current) return;
      let words = '';
      for (let i=0;i<e.results.length;i++) words += e.results[i][0].transcript;
      prompt.value = [before,words].filter(Boolean).join(' ');
    };
    current.onerror = e => {
      if (recognizer !== current) return;
      const messages = {'not-allowed':'麦克风未获授权，请打开浏览器麦克风权限。','audio-capture':'未找到可用的麦克风。','network':'语音识别服务暂时不可用，请检查网络或手动输入。','no-speech':'没有听到语音，请重试。'};
      if (e.error !== 'aborted') setStatus(messages[e.error] || `语音识别失败：${e.error}`, 'error');
    };
    current.onend = () => {
      if (recognizer !== current) return;
      recognizer = null;
      setListening(false);
      if (status.dataset.tone !== 'error') setStatus(prompt.value.trim() ? '语音输入结束，可以继续编辑。' : '语音输入结束。');
    };
    try { current.start(); } catch(e) {
      recognizer = null;
      setListening(false);
      setStatus(`无法启动麦克风：${e.message}`, 'error');
    }
  }
  function makeRequest() {
    return {version:1, prompt:prompt.value.trim(), aspect_ratio:q('videoRatio').value, duration_seconds:Number(q('videoDuration').value), recording};
  }
  function downloadRequest() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(makeRequest(),null,2)], {type:'application/json'}));
    const a = document.createElement('a'); a.href=url; a.download='sceneblocks-video-request.json'; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
    setStatus('生成请求已导出（包含故事描述和录制信息）。','success');
  }
  async function submitVideo() {
    if (busy) return;
    if (!prompt.value.trim()) { setStatus('请先输入或说出故事描述。','error'); prompt.focus(); return; }
    if (!recording?.media_url) { setStatus('本次录制尚未接入视频素材。','error'); return; }
    if (!endpoint.value.trim()) { setStatus('尚未接入 AI 视频服务，请在「生成设置」中填写接口地址。','error'); return; }
    let url;
    try { url = new URL(endpoint.value.trim(), location.href); if (!['https:','http:'].includes(url.protocol)) throw new Error(); } catch { setStatus('请输入有效的 HTTP 或 HTTPS 接口地址。','error'); return; }
    setBusy(true); output.replaceChildren(); controller = new AbortController();
    const timeout = setTimeout(()=>controller?.abort(), 240000);
    setStatus('已向 AI 服务提交生成请求，正在等待结果。');
    status.scrollIntoView({block:'nearest'});
    try {
      const response = await fetch(url, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(makeRequest()),signal:controller.signal});
      if (!response.ok) throw new Error(`服务返回 HTTP ${response.status}`);
      const result = await response.json();
      if (!result.video_url) throw new Error(result.error || '接口未返回 video_url');
      const videoURL = new URL(result.video_url,url); if (!['https:','http:'].includes(videoURL.protocol)) throw new Error('视频链接协议不受支持');
      const video = document.createElement('video'); video.controls=true; video.playsInline=true; video.src=videoURL.href;
      video.addEventListener('error',()=>setStatus('服务返回了视频链接，但浏览器未能播放。','error'));
      const link = document.createElement('a'); link.href=videoURL.href; link.target='_blank'; link.rel='noopener'; link.textContent='打开视频文件';
      output.append(video,link); setStatus('AI 服务已返回视频，已保存到「灵感库 · 我的创意」。','success');
      document.dispatchEvent(new CustomEvent('sceneblocks:video-generated',{detail:{url:videoURL.href,prompt:prompt.value.trim()}}));
    } catch (error) { setStatus(error.name==='AbortError'?'生成请求已取消或超时。':`生成失败：${error.message}`,'error'); }
    finally {
      clearTimeout(timeout); setBusy(false); controller=null;
      if (output.firstChild) output.scrollIntoView({block:'nearest'});
    }
  }
  document.addEventListener('sceneblocks:recording-stop', event => openCreator(event.detail));
  document.addEventListener('sceneblocks:recording-ready', event => {
    if (recording?.id !== event.detail.id || !event.detail.media_url) return;
    recording.media_url = event.detail.media_url;
    refreshRecording();
  });
  q('closeCreator').onclick = () => dialog.close();
  voice.onclick = startDictation;
  q('exportRequest').onclick = downloadRequest;
  generate.onclick = submitVideo;
  dialog.addEventListener('close',()=>{ cancelDictation(); if(controller) controller.abort(); });
  dialog.addEventListener('keydown',e=>e.stopPropagation());
})();
