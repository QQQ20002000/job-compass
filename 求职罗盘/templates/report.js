(function(){
  // 1) 给评分环补无障碍标签
  document.querySelectorAll('.score').forEach(function(el){
    var b = el.querySelector('b');
    el.setAttribute('role','img');
    el.setAttribute('aria-label','匹配度 ' + (b ? b.textContent.trim() : ''));
  });

  // 2) 回到顶部按钮（滚动 480px 后出现）
  var top = document.createElement('button');
  top.className = 'totop';
  top.type = 'button';
  top.setAttribute('aria-label','回到顶部');
  top.textContent = '↑';
  document.body.appendChild(top);
  top.addEventListener('click', function(){
    window.scrollTo({top:0, behavior:'smooth'});
  });
  window.addEventListener('scroll', function(){
    top.classList.toggle('show', window.scrollY > 480);
  }, {passive:true});

  // 3) 反馈口令点击复制
  var toast = document.createElement('div');
  toast.className = 'toast';
  toast.setAttribute('role','status');
  document.body.appendChild(toast);
  var timer;
  function showToast(msg){
    toast.textContent = msg;
    toast.classList.add('show');
    clearTimeout(timer);
    timer = setTimeout(function(){ toast.classList.remove('show'); }, 1800);
  }
  function copyText(text){
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); } catch(e) {}
    document.body.removeChild(ta);
    return Promise.resolve();
  }
  document.querySelectorAll('.slash').forEach(function(el){
    el.setAttribute('role','button');
    el.setAttribute('tabindex','0');
    el.title = '点击复制口令';
    function act(){
      var t = el.textContent.trim();
      copyText(t).then(function(){
        el.classList.add('copied');
        showToast('已复制口令：' + t);
        setTimeout(function(){ el.classList.remove('copied'); }, 1200);
      });
    }
    el.addEventListener('click', act);
    el.addEventListener('keydown', function(e){
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); act(); }
    });
  });

  // 4) v1.3/v1.5 交互：优先级 / 已投 / 已忽略 筛选 + 「标记已投」「不感兴趣」记忆
  //    localStorage 跨天累计（键值按 data-job-id，带日期不会串天）；不可用时退化为页面内状态
  var STORE_KEY = 'jobcompass:applied:v1';
  var IGN_KEY = 'jobcompass:ignored:v1';
  function loadJSON(key){
    try { return JSON.parse(localStorage.getItem(key) || '{}') || {}; } catch(e){ return {}; }
  }
  function saveJSON(key, obj){
    try { localStorage.setItem(key, JSON.stringify(obj)); } catch(e){}
  }
  var applied = loadJSON(STORE_KEY);
  var ignored = loadJSON(IGN_KEY);
  var jobs = Array.prototype.slice.call(document.querySelectorAll('.job'));
  var bar = document.getElementById('jobFilter');
  var stat = document.getElementById('jobStat');
  function jobId(job){
    return job.getAttribute('data-job-id') || (job.querySelector('h3') ? job.querySelector('h3').textContent : 'job');
  }
  function shortName(job){
    var t = job.querySelector('h3');
    var s = (t ? t.textContent : jobId(job)).replace(/\s+/g, ' ').trim();
    return s.length > 14 ? s.slice(0, 14) + '…' : s;
  }
  function jobLabel(job){
    var orgB = job.querySelector('.org b');
    var h3 = job.querySelector('h3');
    var co = orgB ? orgB.textContent.replace(/\s+/g, ' ').trim() : '';
    var ti = h3 ? h3.textContent.replace(/\s+/g, ' ').trim() : jobId(job);
    return co ? (co + ' ' + ti) : ti;
  }
  function buildSyncCommands(){
    var cmds = [];
    jobs.forEach(function(job){
      var id = jobId(job);
      if (ignored[id]) {
        cmds.push('对 ' + jobLabel(job) + ' 不感兴趣');
      } else if (applied[id]) {
        cmds.push('投了 ' + jobLabel(job));
      }
    });
    return cmds;
  }

  // 「已忽略」筛选按钮 + 「复制同步口令」按钮 + 空态提示：由脚本自动补齐（旧 body 无需改动）
  if (bar && !bar.querySelector('.filter-btn[data-filter="ignored"]')) {
    var ignBtn = document.createElement('button');
    ignBtn.className = 'filter-btn filter-btn-ign';
    ignBtn.type = 'button';
    ignBtn.setAttribute('data-filter', 'ignored');
    ignBtn.setAttribute('aria-pressed', 'false');
    ignBtn.textContent = '已忽略 0';
    bar.insertBefore(ignBtn, (stat && stat.parentNode === bar) ? stat : null);
  }
  var syncBtn = null;
  if (bar && !bar.querySelector('#syncCmdBtn')) {
    syncBtn = document.createElement('button');
    syncBtn.className = 'sync-btn';
    syncBtn.id = 'syncCmdBtn';
    syncBtn.type = 'button';
    syncBtn.title = '把本页已标记的「已投 / 不感兴趣」打包成反馈口令，粘贴回对话即可同步台账与岗位库';
    syncBtn.textContent = '复制同步口令';
    bar.insertBefore(syncBtn, (stat && stat.parentNode === bar) ? stat : null);
    syncBtn.addEventListener('click', function(){
      var cmds = buildSyncCommands();
      if (!cmds.length) {
        showToast('还没有标记「已投」或「不感兴趣」的岗位');
        return;
      }
      var text = cmds.join('；');
      copyText(text).then(function(){
        showToast('已复制 ' + cmds.length + ' 条同步口令，粘贴回对话即可更新台账与岗位库');
      });
    });
  } else if (bar) {
    syncBtn = bar.querySelector('#syncCmdBtn');
  }
  var emptyEl = null;
  if (bar && bar.parentNode) {
    emptyEl = document.createElement('p');
    emptyEl.className = 'job-empty';
    emptyEl.id = 'jobEmpty';
    emptyEl.setAttribute('role', 'status');
    bar.parentNode.insertBefore(emptyEl, bar.nextSibling);
  }

  function refresh(){
    var done = 0, ign = 0;
    jobs.forEach(function(job){
      var id = jobId(job);
      var isDone = !!applied[id];
      var isIgn = !!ignored[id];
      job.classList.toggle('done', isDone);
      job.classList.toggle('ignored', isIgn);
      if (isDone) done++;
      if (isIgn) ign++;
      var mb = job.querySelector('.mark-btn');
      if (mb){
        mb.setAttribute('aria-pressed', isDone ? 'true' : 'false');
        mb.textContent = isDone ? '✓ 已投' : '标记已投';
      }
      var ib = job.querySelector('.ignore-btn');
      if (ib){
        ib.setAttribute('aria-pressed', isIgn ? 'true' : 'false');
        ib.textContent = isIgn ? '↩ 恢复推荐' : '不感兴趣';
      }
    });
    if (stat) stat.textContent = '已投 ' + done + ' 条 · 已忽略 ' + ign + ' 条 · 共 ' + jobs.length + ' 条';

    var active = 'all';
    if (bar){
      var cur = bar.querySelector('.filter-btn[aria-pressed="true"]');
      if (cur) active = cur.getAttribute('data-filter') || 'all';
    }
    var shown = 0;
    jobs.forEach(function(job){
      var isDone = job.classList.contains('done');
      var isIgn = job.classList.contains('ignored');
      var show = false;
      if (active === 'ignored') show = isIgn;        // 「已忽略」视图：只看被剔除的，可恢复
      else if (isIgn) show = false;                  // 不感兴趣 = 直接剔除：其余视图一律不显示
      else if (active === 'all') show = true;
      else if (active === 'todo') show = !isDone;
      else if (active === 'done') show = isDone;
      job.classList.toggle('hidden', !show);
      if (show) shown++;
    });

    if (bar){
      var allBtn = bar.querySelector('.filter-btn[data-filter="all"]');
      if (allBtn) allBtn.textContent = '全部 ' + (jobs.length - ign);
      var igBtn2 = bar.querySelector('.filter-btn[data-filter="ignored"]');
      if (igBtn2) igBtn2.textContent = '已忽略 ' + ign;
    }
    if (syncBtn){
      var syncCount = buildSyncCommands().length;
      syncBtn.textContent = syncCount ? ('复制同步口令 (' + syncCount + ')') : '复制同步口令';
      syncBtn.classList.toggle('has-items', syncCount > 0);
    }

    if (emptyEl){
      var msg = '';
      if (shown === 0 && jobs.length > 0){
        if (active === 'ignored'){
          msg = ign ? '' : '还没有标记「不感兴趣」的岗位 —— 在岗位卡右上角点「不感兴趣」，即可把该岗位从推荐里剔除。';
        } else if (active === 'todo'){
          msg = (done === 0 && ign === 0) ? '' : '当前没有「未投」岗位：已投 ' + done + ' 条、已忽略 ' + ign + ' 条。';
        } else if (active === 'done'){
          msg = done === 0 ? '还没有标记「已投」的岗位 —— 在岗位卡右上角点「标记已投」。' : '';
        } else if (active === 'all' && ign > 0){
          msg = '全部 ' + jobs.length + ' 条都已被剔除（已忽略 ' + ign + ' 条）—— 点「已忽略」可查看并恢复。';
        }
      }
      emptyEl.textContent = msg;
      emptyEl.classList.toggle('show', !!msg);
    }
  }

  jobs.forEach(function(job){
    var id = jobId(job);
    var btn = job.querySelector('.mark-btn');
    if (btn){
      btn.addEventListener('click', function(){
        if (applied[id]) { delete applied[id]; } else { applied[id] = new Date().toISOString().slice(0,10); }
        saveJSON(STORE_KEY, applied);
        refresh();
        showToast(applied[id] ? '已标记投递：' + id : '已取消标记：' + id);
      });
    }
    var ig = job.querySelector('.ignore-btn');
    if (ig){
      ig.addEventListener('click', function(){
        if (ignored[id]) {
          delete ignored[id];
          saveJSON(IGN_KEY, ignored);
          refresh();
          showToast('已恢复推荐：' + shortName(job));
        } else {
          ignored[id] = new Date().toISOString().slice(0,10);
          saveJSON(IGN_KEY, ignored);
          refresh();
          showToast('已剔除（不感兴趣）：' + shortName(job) + ' · 点「已忽略」可恢复');
        }
      });
    }
  });

  if (bar){
    bar.addEventListener('click', function(e){
      var b = e.target.closest ? e.target.closest('.filter-btn') : null;
      if (!b) return;
      Array.prototype.forEach.call(bar.querySelectorAll('.filter-btn'), function(x){
        x.setAttribute('aria-pressed', x === b ? 'true' : 'false');
      });
      refresh();
    });
  }
  refresh();

})();
