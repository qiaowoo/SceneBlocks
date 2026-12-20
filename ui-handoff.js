(() => {
  'use strict';

  const q = id => document.getElementById(id);
  const stage = q('stage');
  const monitor = q('monitor');
  // 3 个 Blender 虚拟镜头：点击卡片 -> 切换 Blender 场景相机 -> 8765 预览就是该镜头画面
  const CAMERA_API = 'http://127.0.0.1:8800/api/camera/active';
  const PREVIEW_URL = 'http://127.0.0.1:8765/preview.mjpg';
  const sources = [
    { id: 'stage', label: '顶视', url: PREVIEW_URL, mode: 'stage' },
    { id: 'film', label: '俯视', url: PREVIEW_URL, mode: 'film' },
    { id: 'prop', label: '虚拟摄像头', url: PREVIEW_URL, mode: 'prop' },
  ];

  q('dockViews').innerHTML = `
      <div id="cameraSourceCards">
        ${sources.map(({id, label, url}) => `
          <button type="button" class="camera-source-card" data-source="${id}" aria-pressed="false">
            <span class="source-preview" aria-hidden="true">
              <img class="source-live-img" src="${url}" alt="">
            </span>
            <span class="source-label">${label}</span>
          </button>`).join('')}
      </div>
      <button type="button" id="cameraModelToggle" aria-pressed="false" title="在顶视、俯视里显示或隐藏虚拟摄像头模型">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z"/><circle cx="12" cy="12" r="3"/></svg>
        <span>显示摄像头</span>
      </button>`;
  q('sceneRotationControl').innerHTML = `
        <button type="button" id="trackball" aria-label="旋转整个场景，拖动或使用方向键">
          <svg class="trackball-globe" viewBox="0 0 256 256" aria-hidden="true">
            <defs><clipPath id="globeClip"><circle r="70"/></clipPath></defs>
            <g stroke="#361747" stroke-width="9" stroke-linejoin="round">
              <path d="M139 194h18v20h-18z" fill="#bca9d8"/>
              <ellipse cx="148" cy="224" rx="46" ry="15" fill="#bca9d8"/>
              <ellipse cx="148" cy="219" rx="38" ry="9" fill="#d5c5e5" stroke-width="6"/>
            </g>
            <g transform="translate(118 116) rotate(-18)">
              <path d="M0 -88A88 88 0 0 1 0 88" fill="none" stroke="#361747" stroke-width="22" stroke-linecap="round"/>
              <path d="M0 -88A88 88 0 0 1 0 88" fill="none" stroke="#d5c5e5" stroke-width="11" stroke-linecap="round"/>
              <path d="M-20 -88L4 -106V-70Z" fill="#d5c5e5" stroke="#361747" stroke-width="8" stroke-linejoin="round"/>
              <g clip-path="url(#globeClip)">
                <circle r="70" fill="#b9a5d6"/>
                <circle cx="-7" cy="-8" r="64" fill="#d5c5e5"/>
                <ellipse cx="-30" cy="-38" rx="16" ry="9" fill="#ebe2f5" transform="rotate(-35 -30 -38)"/>
                <g class="globe-grid" fill="none" stroke="#361747" stroke-width="5" stroke-linecap="round"></g>
                <path class="globe-star" d="M0 -12L3.5 -4.5L11.5 -3.7L5.5 1.6L7.2 9.6L0 5.5L-7.2 9.6L-5.5 1.6L-11.5 -3.7L-3.5 -4.5Z" fill="#f7b84a" stroke="#361747" stroke-width="3.5" stroke-linejoin="round"/>
              </g>
              <circle r="70" fill="none" stroke="#361747" stroke-width="9"/>
            </g>
          </svg>
        </button>`;
  q('sceneRotationControl').insertAdjacentHTML('beforeend', `
        <button type="button" id="clearModels" aria-label="一键清除场上的所有模型" title="一键清除场上的所有模型">
          <svg class="clear-models-icon" viewBox="52 48 180 180" aria-hidden="true">
            <g stroke="#361747" stroke-width="10" stroke-linejoin="round" stroke-linecap="round">
              <path d="M66 88h124" fill="none" stroke-width="14"/>
              <path d="M102 88V66c0-8 6-14 14-14h24c8 0 14 6 14 14v22" fill="#d5c5e5"/>
              <path d="M82 88l9 108c1 9 8 15 17 15h40c9 0 16-6 17-15l9-108" fill="#d5c5e5"/>
              <path d="M110 118v56M146 118v56" fill="none" stroke-width="8"/>
            </g>
            <path d="M204 60l5 12 12 5-12 5-5 12-5-12-12-5 12-5z" fill="#f7b84a" stroke="#361747" stroke-width="5" stroke-linejoin="round"/>
          </svg>
        </button>`);
  q('ambientLightControl').innerHTML = `
        <div id="ambientLight" role="slider" tabindex="0" aria-label="环境光，拖动太阳调整时间" aria-valuemin="0" aria-valuemax="100">
          <svg viewBox="-8 -10 112 62" aria-hidden="true">
            <path class="ambient-band-edge" d="M10 46a38 38 0 0 1 76 0"/>
            <path class="ambient-band" d="M10 46a38 38 0 0 1 76 0"/>
            <path class="ambient-path" d="M10 46a38 38 0 0 1 76 0"/>
            <path class="ambient-cloud" d="M-1 45.5a4 4 0 0 1 5-5.5a5 5 0 0 1 9 1.5a3.5 3.5 0 0 1 3 4z"/>
            <path class="ambient-cloud" d="M80 45.5a3.5 3.5 0 0 1 3-4a5 5 0 0 1 9-1.5a4 4 0 0 1 5 5.5z"/>
            <path class="ambient-horizon-edge" d="M0 47h96"/>
            <path class="ambient-horizon" d="M0 47h96"/>
            <g class="ambient-sun"><image href="branding/ambient-sun.png" x="-17" y="-17" width="34" height="34"/></g>
          </svg>
          <output id="ambientTime"></output>
        </div>`;
  document.body.insertAdjacentHTML('beforeend', `
    <section id="cameraMainView" aria-label="摄像头主画面" hidden>
      <img id="cameraMainImg" alt="" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover">
    </section>`);

  const mainView = q('cameraMainView');
  const cameraMainImg = q('cameraMainImg');
  const cards = [...q('cameraSourceCards').querySelectorAll('button')];
  const sceneLibrary = q('sceneLibrary');
  q('dockScenes').append(sceneLibrary);
  sceneLibrary.querySelectorAll('button[data-tooltip]').forEach(button => {
    button.title = button.dataset.tooltip;
  });

  function positionMainView() {
    const rect = stage.getBoundingClientRect();
    Object.assign(mainView.style, { left: `${rect.left}px`, top: `${rect.top}px`, width: `${rect.width}px`, height: `${rect.height}px` });
  }

  let activeSource = sources[0];
  function selectSource(id) {
    const source = sources.find(item => item.id === id) || sources[0];
    activeSource = source;
    cards.forEach(card => {
      const selected = card.dataset.source === source.id;
      card.classList.toggle('is-active', selected);
      card.setAttribute('aria-pressed', String(selected));
    });
    mainView.hidden = false;
    stage.inert = true;
    cameraMainImg.src = source.url;
    positionMainView();
    q('trackball').disabled = false;  // 地球仪现在控制背景旋转，始终可用
    // 切换 Blender 当前镜头（stage / prop / film）
    fetch(CAMERA_API, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode: source.mode }),
    }).catch(() => {});
  }

  cards.forEach(card => card.addEventListener('click', () => selectSource(card.dataset.source)));
  // 虚拟摄像头模型开关：默认隐藏，点击后顶视/俯视里才看得到它
  let cameraModelVisible = false;
  try { cameraModelVisible = localStorage.getItem('sceneblocks-camera-model') === '1'; } catch {}
  function renderCameraModelToggle() {
    const b = q('cameraModelToggle');
    if (!b) return;
    b.classList.toggle('on', cameraModelVisible);
    b.setAttribute('aria-pressed', String(cameraModelVisible));
    b.querySelector('span').textContent = cameraModelVisible ? '隐藏摄像头' : '显示摄像头';
  }
  function sendCameraModel(visible) {
    fetch('http://127.0.0.1:8800/api/camera-model', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ visible: Boolean(visible) }),
    }).catch(() => {});
  }
  const cameraModelToggle = q('cameraModelToggle');
  if (cameraModelToggle) cameraModelToggle.addEventListener('click', () => {
    cameraModelVisible = !cameraModelVisible;
    try { localStorage.setItem('sceneblocks-camera-model', cameraModelVisible ? '1' : '0'); } catch {}
    renderCameraModelToggle();
    sendCameraModel(cameraModelVisible);
  });
  renderCameraModelToggle();
  sendCameraModel(cameraModelVisible);
  new ResizeObserver(positionMainView).observe(stage);
  window.addEventListener('resize', positionMainView);
  new MutationObserver(positionMainView).observe(document.body, {attributes: true, attributeFilter: ['class']});

  // The recording controls publish UI session events for the recording integration.
  const recordToggle = q('recordToggle');
  const recordTime = q('recordTime');
  let recording = null;
  let startedAt = 0;
  let recordingTimer = null;

  function updateRecordingTime() {
    const seconds = Math.floor((performance.now() - startedAt) / 1000);
    recordTime.textContent = `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
  }

  recordToggle.addEventListener('click', () => {
    if (!recording) {
      recording = {id: String(Date.now()), source: activeSource.id, source_label: activeSource.label, duration_seconds: 0, media_url: null};
      startedAt = performance.now();
      updateRecordingTime();
      recordingTimer = setInterval(updateRecordingTime, 250);
      recordToggle.setAttribute('aria-pressed', 'true');
      recordToggle.setAttribute('aria-label', '停止录制');
      recordToggle.title = '停止录制';
      q('recordControl').classList.add('is-recording');
      document.dispatchEvent(new CustomEvent('sceneblocks:recording-start', {detail: recording}));
      return;
    }

    clearInterval(recordingTimer);
    updateRecordingTime();
    const completed = recording;
    completed.duration_seconds = (performance.now() - startedAt) / 1000;
    recording = null;
    recordToggle.setAttribute('aria-pressed', 'false');
    recordToggle.setAttribute('aria-label', '开始录制');
    recordToggle.title = '开始录制';
    q('recordControl').classList.remove('is-recording');
    document.dispatchEvent(new CustomEvent('sceneblocks:recording-stop', {detail: completed}));
  });

  // Visual orientation of the current UI viewport, independent of camera and scene data.
  const trackball = q('trackball');
  let horizontal = 0;
  let vertical = 0;
  let pointer = null;
  const globeGrid = trackball.querySelector('.globe-grid');
  const globeStar = trackball.querySelector('.globe-star');
  const RAD = Math.PI / 180;

  // Orthographic projection of a latitude/longitude point; z > 0 faces the viewer.
  function project(lat, lon, yaw, pitch) {
    const x = Math.cos(lat * RAD) * Math.sin((lon + yaw) * RAD);
    const y = -Math.sin(lat * RAD);
    const z = Math.cos(lat * RAD) * Math.cos((lon + yaw) * RAD);
    return [x * 70, (y * Math.cos(pitch * RAD) + z * Math.sin(pitch * RAD)) * 70, z * Math.cos(pitch * RAD) - y * Math.sin(pitch * RAD)];
  }

  function curve(point) {
    let d = '';
    let drawing = false;
    for (let i = 0; i <= 64; i++) {
      const [x, y, z] = point(i / 64);
      if (z < 0) { drawing = false; continue; }
      d += `${drawing ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`;
      drawing = true;
    }
    return d;
  }

  function drawGlobe(yaw, pitch) {
    const lines = [];
    for (let lon = 0; lon < 360; lon += 45) lines.push(curve(t => project(-90 + 180 * t, lon, yaw, pitch)));
    for (const lat of [-40, 0, 40]) lines.push(curve(t => project(lat, 360 * t, yaw, pitch)));
    globeGrid.innerHTML = lines.filter(Boolean).map(d => `<path d="${d}"/>`).join('');
    const [x, y, z] = project(32, -25, yaw, pitch);
    globeStar.setAttribute('transform', `translate(${x.toFixed(1)} ${y.toFixed(1)}) scale(${(1.6 * Math.max(.2, z)).toFixed(2)} 1.6)`);
    globeStar.style.display = z > .15 ? '' : 'none';
  }
  drawGlobe(0, 0);

  // —— 地球仪 → 旋转 Blender 背景；环境光滑块 → Blender 环境光 ——
  const API_BASE = 'http://127.0.0.1:8800';
  let rotateLast = 0, rotateTimer = null, ambientLast = 0, ambientTimer = null;

  function pushRotate() {
    fetch(API_BASE + '/api/environment/rotate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ yaw: horizontal, tilt: vertical }),
    }).catch(() => {});
  }
  function sendRotate() {
    const now = Date.now();
    if (now - rotateLast > 80) { rotateLast = now; pushRotate(); }
    else if (!rotateTimer) rotateTimer = setTimeout(() => { rotateTimer = null; rotateLast = Date.now(); pushRotate(); }, 80);
  }

  function pushAmbient(detail) {
    fetch(API_BASE + '/api/light/ambient', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(detail),
    }).catch(() => {});
  }
  function sendAmbient(detail) {
    const now = Date.now();
    if (now - ambientLast > 80) { ambientLast = now; pushAmbient(detail); }
    else if (!ambientTimer) ambientTimer = setTimeout(() => { ambientTimer = null; ambientLast = Date.now(); pushAmbient(detail); }, 80);
  }

  // 一键清除场上的所有模型（Blender /clear + 清空 UI 的绑定状态）
  q('clearModels').addEventListener('click', async () => {
    const btn = q('clearModels');
    btn.disabled = true;
    try {
      await fetch(API_BASE + '/api/models/clear', { method: 'POST' });
      state.extras = [];
      selected = null;
      if (typeof draw === 'function') draw();
      window.updateAssetContext?.();
      window.StudioFeedback?.success(btn);
    } catch (err) {
      window.StudioFeedback?.error(btn);
    } finally {
      btn.disabled = false;
    }
  });

  function rotate(dx, dy) {
    horizontal = ((horizontal + dx + 180) % 360 + 360) % 360 - 180;
    vertical = Math.max(-55, Math.min(55, vertical + dy));
    stage.style.setProperty('--scene-angle', `${horizontal}deg`);
    stage.style.setProperty('--scene-tilt', `${vertical * .2}deg`);
    stage.style.setProperty('--scene-compression', Math.cos(vertical * Math.PI / 180));
    drawGlobe(horizontal, vertical * .5);
    sendRotate();
  }

  trackball.addEventListener('pointerdown', event => {
    if (!event.isPrimary || event.button !== 0) return;
    event.preventDefault();
    trackball.focus({preventScroll: true});
    pointer = {id: event.pointerId, x: event.clientX, y: event.clientY};
    trackball.setPointerCapture(event.pointerId);
    trackball.classList.add('is-dragging');
  });
  window.addEventListener('pointermove', event => {
    if (pointer?.id !== event.pointerId) return;
    if (event.pointerType === 'mouse' && event.buttons === 0) {
      finishRotation(event);
      return;
    }
    rotate((event.clientX - pointer.x) * .8, (event.clientY - pointer.y) * .6);
    pointer.x = event.clientX;
    pointer.y = event.clientY;
  });
  function finishRotation(event) {
    if (event.type !== 'blur' && pointer?.id !== event.pointerId) return;
    pointer = null;
    trackball.classList.remove('is-dragging');
  }
  window.addEventListener('pointerup', finishRotation);
  window.addEventListener('pointercancel', finishRotation);
  window.addEventListener('blur', finishRotation);
  trackball.addEventListener('keydown', event => {
    const motion = { ArrowLeft: [-5, 0], ArrowRight: [5, 0], ArrowUp: [0, -5], ArrowDown: [0, 5] }[event.key];
    if (!motion) return;
    event.preventDefault();
    rotate(...motion);
  });

  // Sun position along the day arc: 0 is sunrise, 1 is sunset. Published for the Blender lighting integration.
  const ambient = q('ambientLight');
  const ambientSvg = ambient.querySelector('svg');
  const ambientSun = ambient.querySelector('.ambient-sun');
  let dayPosition = .5;
  let ambientPointer = null;

  function setAmbient(position) {
    dayPosition = Math.max(0, Math.min(1, position));
    const angle = Math.PI * (1 - dayPosition);
    const height = Math.sin(Math.PI * dayPosition);
    const minutes = Math.round((6 * 60 + 12 * 60 * dayPosition) / 5) * 5;
    const time = `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`;
    const phase = dayPosition < .12 ? '日出' : dayPosition > .88 ? '日落' : Math.abs(dayPosition - .5) < .1 ? '正午' : dayPosition < .5 ? '上午' : '下午';
    const mix = (warm, noon) => Math.round(warm + (noon - warm) * height);

    ambientSun.setAttribute('transform', `translate(${48 + 38 * Math.cos(angle)} ${46 - 38 * Math.sin(angle)})`);
    ambientSun.style.filter = `hue-rotate(${-mix(22, 0)}deg) saturate(${(1.4 - .4 * height).toFixed(3)})`;
    ambient.setAttribute('aria-valuenow', String(Math.round(dayPosition * 100)));
    ambient.setAttribute('aria-valuetext', `${time} ${phase}`);
    ambient.title = `环境光 ${time} ${phase}`;
    q('ambientTime').textContent = time;

    const filter = `brightness(${(.8 + .2 * height).toFixed(3)}) sepia(${((1 - height) * .4).toFixed(3)}) saturate(${(1 + (1 - height) * .2).toFixed(3)})`;
    stage.style.setProperty('--ambient-filter', filter);

    const ambientDetail = {
      position: dayPosition,
      time,
      sun_elevation_deg: 70 * height,
      sun_azimuth_deg: 90 + 180 * dayPosition,
      color_temperature_k: Math.round(2500 + 3300 * height),
      strength: .25 + .75 * height,
    };
    document.dispatchEvent(new CustomEvent('sceneblocks:ambient-light', {detail: ambientDetail}));
    sendAmbient(ambientDetail);
  }

  function ambientFromPointer(event) {
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(ambientSvg.getScreenCTM().inverse());
    setAmbient(1 - Math.atan2(Math.max(0, 46 - point.y), point.x - 48) / Math.PI);
  }

  ambient.addEventListener('pointerdown', event => {
    if (!event.isPrimary || event.button !== 0) return;
    event.preventDefault();
    ambient.focus({preventScroll: true});
    ambientPointer = event.pointerId;
    ambient.setPointerCapture(event.pointerId);
    ambient.classList.add('is-dragging');
    ambientFromPointer(event);
  });
  ambient.addEventListener('pointermove', event => {
    if (ambientPointer === event.pointerId) ambientFromPointer(event);
  });
  function finishAmbient(event) {
    if (ambientPointer !== event.pointerId) return;
    ambientPointer = null;
    ambient.classList.remove('is-dragging');
  }
  ambient.addEventListener('pointerup', finishAmbient);
  ambient.addEventListener('pointercancel', finishAmbient);
  ambient.addEventListener('lostpointercapture', finishAmbient);
  ambient.addEventListener('keydown', event => {
    const next = { ArrowLeft: dayPosition - .02, ArrowDown: dayPosition - .02, ArrowRight: dayPosition + .02, ArrowUp: dayPosition + .02, Home: 0, End: 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    setAmbient(next);
  });

  setAmbient(dayPosition);
  selectSource('stage');
})();
