(() => {
  'use strict';

  document.body.insertAdjacentHTML('beforeend', `
    <div class="g" id="viewControls" aria-label="实体摄像头开关">
      <capsule-toggle id="cameraToggle" width="210" height="88" grid borderless title="开启或关闭实体摄像头"></capsule-toggle>
    </div>
  `);

  const q = id => document.getElementById(id);
  q('sceneCamera').append(q('viewControls'));
  const monitor = q('monitor');
  monitor.innerHTML = `
    <div class="camera-screen">
      <video id="realCamera" autoplay playsinline muted></video>
      <div class="camera-placeholder">
        ${ic('cam')}
        <span>真实摄像头未连接</span>
        <button id="startRealCamera" type="button">开启摄像头</button>
      </div>
    </div>
    <div class="camera-label">
      <span class="camera-state"></span>
      <strong>真实摄像头</strong>
      <button id="stopRealCamera" type="button">关闭</button>
    </div>
    <p class="camera-error" role="status" hidden></p>
  `;

  const real = q('realCamera');
  const screen = monitor.querySelector('.camera-screen');
  const cameraState = monitor.querySelector('.camera-state');
  const error = monitor.querySelector('.camera-error');
  const toggle = q('cameraToggle');
  let stream = null;
  let starting = false;
  let stopAfterStart = false;

  function showCameraStatus(active) {
    screen.classList.toggle('active', active);
    cameraState.classList.toggle('connected', active);
    q('stopRealCamera').classList.toggle('visible', active);
    toggle.post?.({ type: 'cc:toggle', checked: active });
  }

  function stopCamera() {
    if (starting) stopAfterStart = true;
    if (stream) stream.getTracks().forEach(track => track.stop());
    stream = null;
    real.srcObject = null;
    showCameraStatus(false);
  }

  async function startCamera() {
    if (starting || stream) return;
    error.hidden = true;
    if (!navigator.mediaDevices?.getUserMedia) {
      error.textContent = '请通过 localhost 或 HTTPS 打开，并使用支持摄像头的浏览器。';
      error.hidden = false;
      showCameraStatus(false);
      window.StudioFeedback?.error(error);
      return;
    }

    starting = true;
    stopAfterStart = false;
    q('startRealCamera').disabled = true;
    try {
      const nextStream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      if (stopAfterStart) {
        nextStream.getTracks().forEach(track => track.stop());
        return;
      }
      stream = nextStream;
      real.srcObject = stream;
      await real.play();
      showCameraStatus(true);
      window.StudioFeedback?.success(monitor);
      stream.getVideoTracks().forEach(track => track.addEventListener('ended', stopCamera));
    } catch (cause) {
      stopCamera();
      error.textContent = cause.name === 'NotAllowedError'
        ? '未获摄像头权限，请在浏览器中允许访问。'
        : `无法连接摄像头：${cause.message}`;
      error.hidden = false;
      window.StudioFeedback?.error(error);
    } finally {
      starting = false;
      q('startRealCamera').disabled = false;
      if (stopAfterStart) showCameraStatus(false);
    }
  }

  q('startRealCamera').addEventListener('click', startCamera);
  q('stopRealCamera').addEventListener('click', stopCamera);
  toggle.addEventListener('change', event => {
    if (event.detail.checked) startCamera();
    else stopCamera();
  });
  window.addEventListener('pagehide', stopCamera);
})();
