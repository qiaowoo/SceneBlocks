(() => {
  'use strict';
  // 外接摄像头小窗已删除，只保留 SceneCamera 兼容接口（扫描绑定流程仍会用到）
  window.SceneCamera = { get active() { return true; }, start() {}, stop() {} };
})();
