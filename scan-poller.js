(() => {
  'use strict';

  const SCAN_STATUS_URL = 'http://127.0.0.1:8800/api/bind/scan-status';
  const BIND_URL = 'http://127.0.0.1:8800/api/bind';

  // UI 占位模型 id -> 后端 STL 素材 id（后续改成后端 /api/assets 动态拉取）
  const MODEL_TO_ASSET = {
    planet: 'planet_stl',
    rocket: 'ship_stl',
    car: 'car',
    dino: 'dino',
    sub: 'ship_stl',
    // 3D 素材分类里的素材（id 与后端 asset id 相同）
    planet_stl: 'planet_stl',
    ship_stl: 'ship_stl',
    space_station: 'space_station',
    car: 'car',
    dino: 'dino',
    mushroom: 'mushroom',
  };

  let timer = null;
  let pendingModel = null;
  let pendingSize = 'medium';

  function statusEl() {
    return document.querySelector('#blockScan .block-scan-status');
  }

  async function poll() {
    let data = null;
    try {
      const res = await fetch(SCAN_STATUS_URL, { cache: 'no-store' });
      data = await res.json();
    } catch (err) {
      return; // 后端未就绪，静默
    }
    if (!data) return;

    // 实时回显：把顶部摄像头识别到的内容写进扫描状态
    if (data.blockId) {
      stop();
      if (statusEl()) statusEl().textContent = `找到 ${data.blockName || '方块'} 啦，正在配对…`;
      // 1) 通知 UI 配对成功
      window.dispatchEvent(new CustomEvent('sceneblocks:block-scanned', {
        detail: { blockId: data.blockId, blockName: data.blockName },
      }));
      // 2) 让后端把 STL 绑定到对应方块（Blender 换模型）
      const assetId = pendingModel ? MODEL_TO_ASSET[pendingModel] : null;
      if (assetId) {
        try {
          await fetch(BIND_URL, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ asset_id: assetId, block_slot_id: data.blockId, size: pendingSize }),
          });
        } catch (err) { /* 忽略 */ }
      }
      return;
    }

    if (statusEl()) {
      const seen = data.detected || [];
      if (seen.length) {
        const names = [...new Set(seen.map(d => d.blockName || d.slot))].join('、');
        statusEl().textContent = `检测到 ${names}，请把它移到识别框内`;
      } else {
        statusEl().textContent = '正在扫描，请把方块放到识别框内…';
      }
    }
  }

  function stop() {
    if (timer) { clearInterval(timer); timer = null; }
  }

  document.addEventListener('sceneblocks:block-scan-start', event => {
    pendingModel = event.detail?.model || null;
    pendingSize = event.detail?.size || 'medium';
    stop();
    timer = setInterval(poll, 150);
  });
  document.addEventListener('sceneblocks:block-scan-size', event => {
    pendingSize = event.detail?.size || pendingSize;
  });
  document.addEventListener('sceneblocks:block-scan-stop', stop);
})();
