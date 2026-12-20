(() => {
  'use strict';

  const SCAN_STATUS_URL = 'http://127.0.0.1:8800/api/bind/scan-status';
  const BIND_URL = 'http://127.0.0.1:8800/api/bind';

  const BLENDER_STATUS_URL = 'http://127.0.0.1:8751/debug';
  const MODEL_SIZE = {small: 0.04, medium: 0.06, large: 0.09, xlarge: 0.15};
  let activeScan = null;

  function statusEl() {
    return document.querySelector('#blockScan .block-scan-status');
  }

  function stop() {
    if (!activeScan) return;
    clearTimeout(activeScan.timer);
    activeScan.controller.abort();
    activeScan = null;
  }

  async function readJson(url, scan, options = {}, timeout = 4000) {
    const response = await fetch(url, {
      ...options,
      cache: 'no-store',
      signal: AbortSignal.any([scan.controller.signal, AbortSignal.timeout(timeout)]),
    });
    if (!response.ok) throw Error(`HTTP ${response.status}`);
    return response.json();
  }

  function emit(name, scan, detail) {
    if (activeScan === scan) {
      window.dispatchEvent(new CustomEvent(name, {detail: {...detail, model: scan.model}}));
    }
  }

  async function bind(scan, detected) {
    const {blockId, blockName} = detected;
    const size = scan.size;
    emit('sceneblocks:block-binding', scan, {blockId, blockName});
    try {
      const result = await readJson(BIND_URL, scan, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({asset_id: scan.model, block_slot_id: blockId, size}),
      }, 32000);
      if (result.error || result.binding?.asset_id !== scan.model || result.binding.block_slot_id !== blockId) {
        throw Error(result.error || '后端返回的绑定结果不一致');
      }
      const filename = result.stl_path?.split(/[\\/]/).pop();
      if (filename !== `${scan.name}.stl` || result.role !== blockId) throw Error('后端模型文件或积木不一致');

      // Blender 的 /bind 先将导入操作入队，因此还需确认模型实际挂在对应积木上。
      const deadline = Date.now() + 20000;
      while (activeScan === scan && Date.now() < deadline) {
        try {
          const status = await readJson(BLENDER_STATUS_URL, scan);
          const ship = status.ships?.find(item => item.role === result.role);
          const matchesModel = ship?.children?.some(name => name.replace(/\.\d+$/, '') === scan.name);
          const matchesSize = Math.abs(ship?.target_length - MODEL_SIZE[size]) < 0.0001;
          if (matchesModel && matchesSize && ship.length > 0) {
            emit('sceneblocks:block-scanned', scan, {blockId, blockName});
            return;
          }
        } catch (err) {
          if (activeScan !== scan) return;
        }
        await new Promise(resolve => setTimeout(resolve, 300));
      }
      throw Error('Blender 未确认加载，请重新扫描');
    } catch (err) {
      emit('sceneblocks:block-bind-error', scan, {message: `配对失败：${err.message}`});
    }
  }

  async function poll(scan) {
    if (activeScan !== scan) return;
    let data;
    try {
      data = await readJson(SCAN_STATUS_URL, scan);
    } catch (err) {
      // 识别服务暂时不在线时，继续等待扫描超时或恢复。
    }
    if (activeScan !== scan) return;
    if (data?.blockId) {
      await bind(scan, data);
      return;
    }

    if (data && statusEl()) {
      const seen = data.detected || [];
      const names = [...new Set(seen.map(d => d.blockName || d.slot))].join('、');
      statusEl().textContent = names ? `检测到 ${names}，请把它移到识别框内` : '正在扫描，请把方块放到识别框内…';
    }
    scan.timer = setTimeout(() => poll(scan), 150);
  }

  document.addEventListener('sceneblocks:block-scan-start', event => {
    stop();
    const {model, name, size = 'medium'} = event.detail || {};
    if (!model || !name) return;
    activeScan = {model, name, size, timer: null, controller: new AbortController()};
    poll(activeScan);
  });
  document.addEventListener('sceneblocks:block-scan-size', event => {
    if (activeScan) activeScan.size = event.detail?.size || activeScan.size;
  });
  document.addEventListener('sceneblocks:block-scan-stop', stop);
})();
