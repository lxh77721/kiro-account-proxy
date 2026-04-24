
// i18n 翻译
const LANG = "zh";
const I18N = {
  "status.connected": "已连接",
  "status.noAccounts": "已启动(无账号)",
  "status.disconnected": "未连接",
  "status.failed": "连接失败",
  "status.port": "端口",
  "status.running": "运行",
  "common.copied": "已复制",
  "common.enabled": "启用",
  "common.disabled": "禁用",
  "common.delete": "删除",
  "common.loading": "加载中...",
  "common.restore": "恢复",
  "accounts.available": "可用",
  "accounts.cooldown": "冷却中",
  "accounts.unhealthy": "不健康",
  "accounts.suspended": "已封禁",
  "accounts.requests": "请求数",
  "accounts.errors": "错误数",
  "accounts.token": "Token",
  "accounts.tokenValid": "有效",
  "accounts.tokenExpiring": "即将过期",
  "accounts.tokenExpired": "已过期",
  "accounts.queryUsage": "查询用量",
  "accounts.refreshToken": "刷新 Token",
  "accounts.details": "详情",
  "accounts.restore": "恢复",
  "accounts.noAccounts": "暂无账号，请点击\"扫描 Token\"",
  "accounts.scan": "扫描 Token",
  "accounts.alreadyAdded": "已添加",
  "msg.confirmDelete": "确定删除此账号?",
  "msg.refreshSuccess": "刷新成功",
  "msg.refreshFailed": "刷新失败",
  "msg.scanFailed": "扫描失败",
  "msg.noTokensFound": "未找到 Token 文件",
  "time.seconds": "秒",
  "time.minutes": "分钟",
  "time.hours": "小时",
  "monitor.totalRequests": "总请求",
  "monitor.errorCount": "错误数",
  "monitor.errorRate": "Error Rate",
  "monitor.availableAccounts": "可用账号",
  "monitor.cooldownAccounts": "冷却中",
  "monitor.noCooldown": "No accounts in cooldown",
  "monitor.testing": "Testing...",
  "monitor.testFailed": "Test failed",
  "monitor.latency": "Latency",
  "monitor.remaining": "Remaining",
  "flows.totalRequests": "总请求",
  "flows.completed": "完成",
  "flows.error": "错误",
  "flows.errorRate": "Error Rate",
  "flows.avgLatency": "Avg Latency",
  "flows.inputTokens": "Input Tokens",
  "flows.outputTokens": "Output Tokens",
  "flows.noRecords": "No request records",
  "flows.streaming": "流式中",
  "flows.pending": "等待中",
  "flows.bookmark": "Bookmark",
  "flows.unbookmark": "Unbookmark",
  "logs.path": "Path",
  "logs.status": "Status",
  "settings.status": "Status",
  "settings.globalRPM": "Global RPM",
  "settings.cooldownLabel": "429 Cooldown",
  "settings.cooldownDisabled": "429 Cooldown: Disabled",
  "docs.loadFailed": "Failed to load document",
  "warning.errorRetry.title": "⚠️ 关闭错误重试策略",
  "warning.errorRetry.message": "关闭此策略后，当对话历史过长时，代理将不会自动截断重试。手动处理：在 Claude Code 中输入 /clear 清空历史。",
  "warning.autoTruncate.title": "⚠️ 关闭自动截断策略",
  "warning.autoTruncate.message": "关闭此策略后，代理将不会在发送前自动截断过长的历史消息。建议：如果关闭此策略，请启用错误重试。",
  "warning.smartSummary.title": "关闭智能摘要策略",
  "warning.smartSummary.message": "关闭此策略后，代理将不会用 AI 生成早期对话摘要。不会产生额外的 API 调用。",
  "warning.preEstimate.title": "关闭预估检测策略",
  "warning.preEstimate.message": "关闭此策略后，代理将不会在发送前预估 token 数量。建议：如果关闭此策略，请启用错误重试。"
};
function _(key) { return I18N[key] || key; }


const $=s=>document.querySelector(s);
const $$=s=>document.querySelectorAll(s);

function copy(text){
  navigator.clipboard.writeText(text).then(()=>{
    const toast=document.createElement('div');
    toast.textContent=_('common.copied');
    toast.style.cssText='position:fixed;bottom:2rem;left:50%;transform:translateX(-50%);background:var(--accent);color:var(--bg);padding:0.5rem 1rem;border-radius:6px;font-size:0.875rem;z-index:1000';
    document.body.appendChild(toast);
    setTimeout(()=>toast.remove(),1500);
  });
}

function copyEnvTemp(){
  const url=location.origin;
  copy(`export ANTHROPIC_BASE_URL="${url}"
export ANTHROPIC_AUTH_TOKEN="sk-any"
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`);
}

function copyEnvPerm(){
  const url=location.origin;
  copy(`# 写入 Claude Code 配置文件（推荐）
mkdir -p ~/.claude
cat > ~/.claude/settings.json << 'EOF'
{
  "env": {
    "ANTHROPIC_BASE_URL": "${url}",
    "ANTHROPIC_AUTH_TOKEN": "sk-any",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"
  }
}
EOF
echo "配置完成，请重新打开终端运行 claude"`);
}

function copyEnvClear(){
  copy(`# 删除 Claude Code 配置
rm -f ~/.claude/settings.json
unset ANTHROPIC_BASE_URL ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC
echo "配置已清除"`);
}

function formatUptime(s){
  if(s<60)return s+_('time.seconds');
  if(s<3600)return Math.floor(s/60)+_('time.minutes');
  return Math.floor(s/3600)+_('time.hours')+Math.floor((s%3600)/60)+_('time.minutes');
}

function escapeHtml(text){
  const div=document.createElement('div');
  div.textContent=text;
  return div.innerHTML;
}

// Tabs
$$('.tab').forEach(t=>t.onclick=()=>{
  $$('.tab').forEach(x=>x.classList.remove('active'));
  $$('.panel').forEach(x=>x.classList.remove('active'));
  t.classList.add('active');
  $('#'+t.dataset.tab).classList.add('active');
  if(t.dataset.tab==='monitor'){loadStats();loadQuota();}
  if(t.dataset.tab==='logs')loadLogs();
  if(t.dataset.tab==='accounts')loadAccounts();
  if(t.dataset.tab==='flows'){loadFlowStats();loadFlows();}
});

// Status
async function checkStatus(){
  try{
    const r=await fetch('/api/status');
    const d=await r.json();
    $('#statusDot').className='status-dot '+(d.ok?'ok':'err');
    const statusMsg = d.ok ? (d.has_accounts ? _('status.connected') : _('status.noAccounts')) : _('status.disconnected');
    $('#statusText').textContent=statusMsg;
    if(d.port) {
      $('#portInfo').textContent=_('status.port')+' '+d.port;
      if($('#currentPort'))$('#currentPort').textContent=d.port;
      if($('#newPort'))$('#newPort').value=d.port;
    }
    if(d.stats)$('#uptime').textContent=_('status.running')+' '+formatUptime(d.stats.uptime_seconds);
  }catch(e){
    $('#statusDot').className='status-dot err';
    $('#statusText').textContent=_('status.failed');
  }
}
checkStatus();
setInterval(checkStatus,30000);

function copyRestartCmd(){
  const port=$('#newPort').value;
  const isWindows=navigator.platform.indexOf('Win')>-1;
  const cmd=isWindows?`python run.py ${port}`:`python run.py ${port}`;
  copy(cmd);
}

// URLs
$('#baseUrl').textContent=location.origin;
$$('.pyUrl').forEach(e=>e.textContent=location.origin);

// 文档浏览
let docsData = [];
let currentDoc = null;

// 简单的 Markdown 渲染
function renderMarkdown(text) {
  return text
    .replace(/```(\w*)\n([\s\S]*?)```/g, '<pre><code class="lang-$1">$2</code></pre>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/^#### (.+)$/gm, '<h4>$1</h4>')
    .replace(/^### (.+)$/gm, '<h3>$1</h3>')
    .replace(/^## (.+)$/gm, '<h2>$1</h2>')
    .replace(/^# (.+)$/gm, '<h1>$1</h1>')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank">$1</a>')
    .replace(/^- (.+)$/gm, '<li>$1</li>')
    .replace(/(<li>.*<\/li>\n?)+/g, '<ul>$&</ul>')
    .replace(/^\d+\. (.+)$/gm, '<li>$1</li>')
    .replace(/^> (.+)$/gm, '<blockquote>$1</blockquote>')
    .replace(/^---$/gm, '<hr>')
    .replace(/\|(.+)\|/g, function(match) {
      const cells = match.split('|').filter(c => c.trim());
      if (cells.every(c => /^[\s-:]+$/.test(c))) return '';
      const tag = match.includes('---') ? 'th' : 'td';
      return '<tr>' + cells.map(c => '<' + tag + '>' + c.trim() + '</' + tag + '>').join('') + '</tr>';
    })
    .replace(/(<tr>.*<\/tr>\n?)+/g, '<table>$&</table>')
    .replace(/\n\n/g, '</p><p>')
    .replace(/\n/g, '<br>');
}

async function loadDocs() {
  try {
    const r = await fetch('/api/docs');
    const d = await r.json();
    docsData = d.docs || [];
    
    // 渲染导航
    $('#docsNav').innerHTML = docsData.map((doc, i) => 
      '<a class="docs-nav-item' + (i === 0 ? ' active' : '') + '" data-id="' + doc.id + '" onclick="showDoc(\'' + doc.id + '\')">' + doc.title + '</a>'
    ).join('');
    
    // 显示第一个文档
    if (docsData.length > 0) {
      showDoc(docsData[0].id);
    }
  } catch (e) {
    $('#docsContent').innerHTML = '<p style="color:var(--error)">加载文档失败</p>';
  }
}

async function showDoc(id) {
  // 更新导航状态
  $$('.docs-nav-item').forEach(item => {
    item.classList.toggle('active', item.dataset.id === id);
  });
  
  // 获取文档内容
  try {
    const r = await fetch('/api/docs/' + id);
    const d = await r.json();
    currentDoc = d;
    $('#docsContent').innerHTML = renderMarkdown(d.content);
  } catch (e) {
    $('#docsContent').innerHTML = '<p style="color:var(--error)">'+_('docs.loadFailed')+'</p>';
  }
}

// 页面加载时加载文档
loadDocs();

// Stats
async function loadStats(){
  try{
    const r=await fetch('/api/stats');
    const d=await r.json();
    $('#statsGrid').innerHTML=`
      <div class="stat-item"><div class="stat-value">${d.total_requests}</div><div class="stat-label">${_('monitor.totalRequests')}</div></div>
      <div class="stat-item"><div class="stat-value">${d.total_errors}</div><div class="stat-label">${_('monitor.errorCount')}</div></div>
      <div class="stat-item"><div class="stat-value">${d.error_rate}</div><div class="stat-label">${_('monitor.errorRate')}</div></div>
      <div class="stat-item"><div class="stat-value">${d.accounts_available}/${d.accounts_total}</div><div class="stat-label">${_('monitor.availableAccounts')}</div></div>
      <div class="stat-item"><div class="stat-value">${d.accounts_cooldown||0}</div><div class="stat-label">${_('monitor.cooldownAccounts')}</div></div>
    `;
  }catch(e){console.error(e)}
}

// Quota
async function loadQuota(){
  try{
    const r=await fetch('/api/quota');
    const d=await r.json();
    if(d.exceeded_credentials&&d.exceeded_credentials.length>0){
      $('#quotaStatus').innerHTML=d.exceeded_credentials.map(c=>`
        <div style="display:flex;justify-content:space-between;align-items:center;padding:0.5rem;background:var(--bg);border-radius:4px;margin-bottom:0.5rem">
          <span><span class="badge warn">${_('accounts.cooldown')}</span> ${c.credential_id}</span>
          <span style="color:var(--muted);font-size:0.8rem">${_('monitor.remaining')} ${c.remaining_seconds}${_('time.seconds')}</span>
          <button class="secondary small" onclick="restoreAccount('${c.credential_id}')">${_('common.restore')}</button>
        </div>
      `).join('');
    }else{
      $('#quotaStatus').innerHTML='<p style="color:var(--muted)">'+_('monitor.noCooldown')+'</p>';
    }
  }catch(e){console.error(e)}
}

// Speedtest
async function runSpeedtest(){
  $('#speedtestBtn').disabled=true;
  $('#speedtestResult').textContent=_('monitor.testing');
  try{
    const r=await fetch('/api/speedtest',{method:'POST'});
    const d=await r.json();
    $('#speedtestResult').textContent=d.ok?`${_('monitor.latency')}: ${d.latency_ms.toFixed(0)}ms (${d.account_id})`:_('monitor.testFailed')+': '+d.error;
  }catch(e){$('#speedtestResult').textContent=_('monitor.testFailed')}
  $('#speedtestBtn').disabled=false;
}

// Logs
async function loadLogs(){
  try{
    const r=await fetch('/api/logs?limit=50');
    const d=await r.json();
    $('#logTable').innerHTML=(d.logs||[]).map(l=>`
      <tr>
        <td>${new Date(l.timestamp*1000).toLocaleTimeString()}</td>
        <td>${l.path}</td>
        <td>${l.model||'-'}</td>
        <td>${l.account_id||'-'}</td>
        <td><span class="badge ${l.status<400?'success':l.status<500?'warn':'error'}">${l.status}</span></td>
        <td>${l.duration_ms.toFixed(0)}ms</td>
      </tr>
    `).join('');
  }catch(e){console.error(e)}
}

// Accounts
async function loadAccounts(){
  try{
    const r=await fetch('/api/accounts');
    const d=await r.json();
    if(!d.accounts||d.accounts.length===0){
      $('#accountList').innerHTML='<p style="color:var(--muted)">'+_('accounts.noAccounts')+'</p>';
      return;
    }
    $('#accountList').innerHTML=d.accounts.map(a=>{
      const statusBadge=a.status==='active'?'success':a.status==='cooldown'?'warn':a.status==='suspended'?'error':'error';
      const statusTextMap={active:_('accounts.available'),cooldown:_('accounts.cooldown'),unhealthy:_('accounts.unhealthy'),disabled:_('common.disabled'),suspended:_('accounts.suspended')};
      const statusText=statusTextMap[a.status]||a.status;
      const authBadge=a.auth_method==='idc'?'info':'success';
      const authText=a.auth_method==='idc'?'IdC':'Social';
      const tokenStatus=a.token_expired?_('accounts.tokenExpired'):a.token_expiring_soon?_('accounts.tokenExpiring'):_('accounts.tokenValid');
      const tokenBadge=a.token_expired?'error':a.token_expiring_soon?'warn':'success';
      return `
        <div class="account-card">
          <div class="account-header">
            <div class="account-name">
              <span class="badge ${statusBadge}">${statusText}</span>
              <span class="badge ${authBadge}">${authText}</span>
              <span>${a.name}</span>
            </div>
            <span style="color:var(--muted);font-size:0.75rem">${a.id}</span>
          </div>
          <div class="account-meta">
            <div class="account-meta-item"><span>${_('accounts.requests')}</span><span>${a.request_count}</span></div>
            <div class="account-meta-item"><span>${_('accounts.errors')}</span><span>${a.error_count}</span></div>
            <div class="account-meta-item"><span>${_('accounts.token')}</span><span class="badge ${tokenBadge}">${tokenStatus}</span></div>
            ${a.cooldown_remaining?`<div class="account-meta-item"><span>${_('accounts.cooldown')}</span><span>${a.cooldown_remaining}s</span></div>`:''}
          </div>
          <div id="usage-${a.id}" class="account-usage" style="display:none;margin-top:0.75rem;padding:0.75rem;background:var(--bg);border-radius:6px"></div>
          <div class="account-actions">
            <button class="secondary small" onclick="queryUsage('${a.id}')">${_('accounts.queryUsage')}</button>
            <button class="secondary small" onclick="refreshToken('${a.id}')">${_('accounts.refreshToken')}</button>
            <button class="secondary small" onclick="viewAccountDetail('${a.id}')">${_('accounts.details')}</button>
            ${a.status==='cooldown'?`<button class="secondary small" onclick="restoreAccount('${a.id}')">${_('accounts.restore')}</button>`:''}
            <button class="secondary small" onclick="toggleAccount('${a.id}')">${a.enabled?_('common.disabled'):_('common.enabled')}</button>
            <button class="secondary small" onclick="deleteAccount('${a.id}')" style="color:var(--error)">${_('common.delete')}</button>
          </div>
        </div>
      `;
    }).join('');
  }catch(e){console.error(e)}
}

async function queryUsage(id){
  const usageDiv=$('#usage-'+id);
  usageDiv.style.display='block';
  usageDiv.innerHTML='<span style="color:var(--muted)">查询中...</span>';
  try{
    const r=await fetch('/api/accounts/'+id+'/usage');
    const d=await r.json();
    if(d.ok){
      const u=d.usage;
      const pct=u.usage_limit>0?((u.current_usage/u.usage_limit)*100).toFixed(1):0;
      const barColor=u.is_low_balance?'var(--error)':'var(--success)';
      usageDiv.innerHTML=`
        <div style="display:flex;justify-content:space-between;margin-bottom:0.5rem">
          <span style="font-weight:500">${u.subscription_title}</span>
          <span class="badge ${u.is_low_balance?'error':'success'}">${u.is_low_balance?'余额不足':'正常'}</span>
        </div>
        <div style="background:var(--border);border-radius:4px;height:8px;margin-bottom:0.5rem;overflow:hidden">
          <div style="background:${barColor};height:100%;width:${pct}%;transition:width 0.3s"></div>
        </div>
        <div style="display:grid;grid-template-columns:repeat(2,1fr);gap:0.5rem;font-size:0.8rem">
          <div><span style="color:var(--muted)">已用:</span> ${u.current_usage.toFixed(2)}</div>
          <div><span style="color:var(--muted)">总额:</span> ${u.usage_limit.toFixed(2)}</div>
          <div><span style="color:var(--muted)">余额:</span> ${u.balance.toFixed(2)}</div>
          <div><span style="color:var(--muted)">使用率:</span> ${pct}%</div>
        </div>
      `;
    }else{
      usageDiv.innerHTML=`<span style="color:var(--error)">查询失败: ${d.error}</span>`;
    }
  }catch(e){
    usageDiv.innerHTML=`<span style="color:var(--error)">查询失败: ${e.message}</span>`;
  }
}

async function refreshToken(id){
  try{
    const r=await fetch('/api/accounts/'+id+'/refresh',{method:'POST'});
    const d=await r.json();
    alert(d.ok?'刷新成功':'刷新失败: '+d.message);
    loadAccounts();
  }catch(e){alert('刷新失败: '+e.message)}
}

async function refreshAllTokens(){
  try{
    const r=await fetch('/api/accounts/refresh-all',{method:'POST'});
    const d=await r.json();
    alert(`刷新完成: ${d.refreshed} 个账号`);
    loadAccounts();
  }catch(e){alert('刷新失败: '+e.message)}
}

async function restoreAccount(id){
  try{
    await fetch('/api/accounts/'+id+'/restore',{method:'POST'});
    loadAccounts();
    loadQuota();
  }catch(e){alert('恢复失败: '+e.message)}
}

async function viewAccountDetail(id){
  try{
    const r=await fetch('/api/accounts/'+id);
    const d=await r.json();
    alert(`账号: ${d.name}\nID: ${d.id}\n状态: ${d.status}\n请求数: ${d.request_count}\n错误数: ${d.error_count}`);
  }catch(e){alert('获取详情失败: '+e.message)}
}

async function toggleAccount(id){
  await fetch('/api/accounts/'+id+'/toggle',{method:'POST'});
  loadAccounts();
}

async function deleteAccount(id){
  if(confirm('确定删除此账号?')){
    await fetch('/api/accounts/'+id,{method:'DELETE'});
    loadAccounts();
  }
}

function showAddAccount(){
  const path=prompt('输入 Token 文件路径:');
  if(path){
    const name=prompt('账号名称:','账号');
    fetch('/api/accounts',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({name,token_path:path})
    }).then(r=>r.json()).then(d=>{
      if(d.ok)loadAccounts();
      else alert(d.detail||'添加失败');
    });
  }
}

async function scanTokens(){
  try{
    const r=await fetch('/api/token/scan');
    const d=await r.json();
    const panel=$('#scanResults');
    const list=$('#scanList');
    if(d.tokens&&d.tokens.length>0){
      panel.style.display='block';
      list.innerHTML=d.tokens.map(t=>{
        const path=encodeURIComponent(t.path||'');
        const name=encodeURIComponent(t.name||'');
        return `
        <div style="display:flex;justify-content:space-between;align-items:center;padding:0.75rem;border:1px solid var(--border);border-radius:6px;margin-bottom:0.5rem">
          <div>
            <div>${t.name}</div>
            <div style="color:var(--muted);font-size:0.75rem">${t.path}</div>
          </div>
          ${t.already_added?'<span class="badge info">已添加</span>':`<button class="secondary small" data-path="${path}" data-name="${name}" onclick="addFromScan(decodeURIComponent(this.dataset.path),decodeURIComponent(this.dataset.name))">添加</button>`}
        </div>
        `;
      }).join('');
    }else{
      alert('未找到 Token 文件');
    }
  }catch(e){alert('扫描失败: '+e.message)}
}

async function addFromScan(path,name){
  try{
    const r=await fetch('/api/token/add-from-scan',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({path,name})
    });
    const d=await r.json();
    if(d.ok){
      loadAccounts();
      scanTokens();
    }else{
      alert(d.detail||'添加失败');
    }
  }catch(e){alert('添加失败: '+e.message)}
}

async function checkTokens(){
  try{
    const r=await fetch('/api/token/refresh-check',{method:'POST'});
    const d=await r.json();
    let msg='Token 状态:\n\n';
    (d.accounts||[]).forEach(a=>{
      const status=a.valid?'✅ 有效':'❌ 无效';
      msg+=`${a.name}: ${status}\n`;
    });
    alert(msg);
  }catch(e){alert('检查失败: '+e.message)}
}

// 远程登录链接
let remoteLoginPollTimer=null;
const REGISTER_MAILBOX_PRESETS={
  tempmail_lol:{
    help:'TempMail.lol 会自动创建邮箱。可选填写 domain / prefix，避免随机域名收不到 Kiro 验证码。',
    example:'{\n  "domain": "tohal.org",\n  "prefix": "kirotest"\n}'
  },
  duckmail:{
    help:'必填字段：api_url、provider_url、bearer。',
    example:'{\n  "api_url": "https://your-duckmail-gateway",\n  "provider_url": "https://api.mail.tm",\n  "bearer": "your-token"\n}'
  },
  cfworker:{
    help:'必填字段：api_url、admin_token。可选：domain、fingerprint。',
    example:'{\n  "api_url": "https://mail.example.com",\n  "admin_token": "your-admin-token",\n  "domain": "example.com"\n}'
  },
  freemail:{
    help:'必填字段：api_url，且需要 admin_token 或 username/password 其中一组。',
    example:'{\n  "api_url": "https://freemail.example.com",\n  "admin_token": "your-admin-token"\n}'
  },
  moemail:{
    help:'必填字段：api_url。可选：session_token 或 username/password。',
    example:'{\n  "api_url": "https://mail.sall.cc",\n  "session_token": "optional-session-token"\n}'
  },
  testmail:{
    help:'必填字段：api_key、namespace。可选：api_url、tag_prefix。',
    example:'{\n  "api_key": "your-api-key",\n  "namespace": "your-namespace",\n  "tag_prefix": "kiro"\n}'
  },
  laoudo:{
    help:'必填字段：auth_token、email、account_id。使用你现有的 Laoudo 邮箱。',
    example:'{\n  "auth_token": "your-auth-token",\n  "email": "user@example.com",\n  "account_id": "123456"\n}'
  }
};

async function createRemoteLogin(){
  try{
    const r=await fetch('/api/remote-login/create',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({})});
    const d=await r.json();
    if(!d.ok){alert('创建失败: '+d.error);return;}
    $('#remoteLoginPanel').style.display='block';
    $('#remoteLoginContent').innerHTML=`
      <div style="text-align:center;padding:1rem">
        <p style="margin-bottom:1rem">将此链接发送到有浏览器的机器上完成登录：</p>
        <div style="background:var(--bg);padding:1rem;border-radius:8px;margin-bottom:1rem;word-break:break-all;font-family:monospace;font-size:0.875rem">${d.login_url}</div>
        <button onclick="copy('${d.login_url}')">复制链接</button>
        <p style="color:var(--muted);font-size:0.75rem;margin-top:1rem">链接有效期 10 分钟</p>
        <p style="color:var(--muted);font-size:0.875rem;margin-top:0.5rem" id="remoteLoginStatus">等待登录...</p>
      </div>
    `;
    startRemoteLoginPoll(d.session_id);
  }catch(e){alert('创建失败: '+e.message)}
}

function startRemoteLoginPoll(sessionId){
  if(remoteLoginPollTimer)clearInterval(remoteLoginPollTimer);
  remoteLoginPollTimer=setInterval(async()=>{
    try{
      const r=await fetch('/api/remote-login/'+sessionId+'/status');
      const d=await r.json();
      if(d.status==='completed'){
        $('#remoteLoginStatus').textContent='✅ 登录成功！';
        $('#remoteLoginStatus').style.color='var(--success)';
        clearInterval(remoteLoginPollTimer);
        setTimeout(()=>{$('#remoteLoginPanel').style.display='none';loadAccounts();},1500);
      }else if(d.status==='failed'){
        $('#remoteLoginStatus').textContent='❌ 登录失败';
        $('#remoteLoginStatus').style.color='var(--error)';
        clearInterval(remoteLoginPollTimer);
      }
    }catch(e){}
  },3000);
}

function updateRegisterMailboxFields(){
  const provider=$('#registerMailboxProvider')?.value||'';
  const usingMailbox=!!provider;
  const configWrap=$('#registerMailboxConfigWrap');
  const emailInput=$('#registerEmail');
  const otpSection=$('#registerOtpSection');
  const verifyBtn=$('#registerVerifyBtn');
  const help=$('#registerMailboxHelp');
  const config=$('#registerMailboxConfig');
  const timeout=$('#registerOtpTimeout');
  const preset=REGISTER_MAILBOX_PRESETS[provider];
  if(configWrap)configWrap.style.display=usingMailbox?'block':'none';
  if(emailInput){
    emailInput.disabled=usingMailbox;
    emailInput.placeholder=usingMailbox?'邮箱将由所选邮箱服务自动创建':'name@example.com';
    if(usingMailbox)emailInput.value='';
  }
  if(timeout)timeout.disabled=!usingMailbox;
  if(otpSection)otpSection.style.display='none';
  if(verifyBtn)verifyBtn.style.display='none';
  if(help)help.textContent=preset?.help||'';
  if(config){
    if(usingMailbox){
      const current=config.value.trim();
      if(!current||current===Object.values(REGISTER_MAILBOX_PRESETS).map(item=>item.example).find(v=>v===current)){
        config.value=preset?.example||'{}';
      }
    }else{
      config.value='';
    }
  }
}

// 注册面板
function setRegisterStatus(message,color='var(--muted)'){
  const el=$('#registerStatus');
  if(!el)return;
  el.textContent=message||'';
  el.style.color=color;
}

function renderRegisterLogs(logs){
  const el=$('#registerLogs');
  if(!el)return;
  if(logs&&logs.length){
    el.style.display='block';
    el.textContent=logs.join('\n');
    el.scrollTop=el.scrollHeight;
  }else{
    el.style.display='none';
    el.textContent='';
  }
}

function stopKiroRegisterPoll(){
  if(kiroRegisterPollTimer){
    clearInterval(kiroRegisterPollTimer);
    kiroRegisterPollTimer=null;
  }
}

function showRegisterPasswordHint(password){
  const hint=$('#registerPasswordHint');
  if(!hint)return;
  if(password){
    hint.style.display='block';
    hint.textContent='自动生成的密码：'+password;
  }else{
    hint.style.display='none';
    hint.textContent='';
  }
}

function applyKiroRegisterState(data){
  const startBtn=$('#registerStartBtn');
  const verifyBtn=$('#registerVerifyBtn');
  const otpSection=$('#registerOtpSection');
  const status=data.status||'';
  const message=data.message||'';

  renderRegisterLogs(data.logs||[]);
  showRegisterPasswordHint(data.generated_password||data.password||'');

  if(status==='awaiting_otp'){
    otpSection.style.display='block';
    verifyBtn.style.display='inline-block';
    startBtn.disabled=false;
    verifyBtn.disabled=false;
    setRegisterStatus(message||'验证码已发送，请输入验证码继续。', 'var(--success)');
    return;
  }

  if(status==='verifying'){
    otpSection.style.display='block';
    verifyBtn.style.display='inline-block';
    startBtn.disabled=true;
    verifyBtn.disabled=true;
    setRegisterStatus(message||'正在校验验证码并完成注册...', 'var(--info)');
    return;
  }

  if(status==='completed'){
    stopKiroRegisterPoll();
    startBtn.disabled=false;
    verifyBtn.disabled=true;
    setRegisterStatus(message||'注册完成，账号已添加到当前项目。', 'var(--success)');
    if(data.account_id){
      kiroRegisterSessionId=null;
      setTimeout(()=>{$('#registerPanel').style.display='none';loadAccounts();},1500);
    }
    return;
  }

  if(status==='failed'){
    stopKiroRegisterPoll();
    startBtn.disabled=false;
    verifyBtn.disabled=false;
    setRegisterStatus(data.error||message||'注册失败', 'var(--error)');
    return;
  }

  if(status==='cancelled'){
    stopKiroRegisterPoll();
    startBtn.disabled=false;
    verifyBtn.disabled=false;
    setRegisterStatus('注册已取消', 'var(--muted)');
    return;
  }

  otpSection.style.display='none';
  verifyBtn.style.display='none';
  startBtn.disabled=true;
  verifyBtn.disabled=true;
  if(status==='preparing_mailbox'){
    setRegisterStatus(message||'正在创建邮箱账号...', 'var(--info)');
  }else if(status==='waiting_mailbox_otp'){
    setRegisterStatus(message||'正在等待邮箱验证码，请留意日志输出。', 'var(--info)');
  }else{
    setRegisterStatus(message||'正在初始化注册流程...', 'var(--info)');
  }
}

async function pollKiroRegisterStatus(){
  if(!kiroRegisterSessionId)return;
  try{
    const r=await fetch('/api/kiro/register/'+kiroRegisterSessionId+'/status');
    const d=await r.json();
    if(!d.ok && !d.status){
      stopKiroRegisterPoll();
      $('#registerStartBtn').disabled=false;
      $('#registerVerifyBtn').disabled=false;
      setRegisterStatus(d.error||'获取注册状态失败', 'var(--error)');
      return;
    }
    if(d.session_id||d.status||d.logs){
      applyKiroRegisterState(d);
    }
    if(d.status==='completed' || d.status==='failed' || d.status==='cancelled'){
      stopKiroRegisterPoll();
    }
  }catch(e){
    setRegisterStatus('获取注册状态失败：'+e.message, 'var(--error)');
  }
}

function startKiroRegisterPoll(sessionId){
  kiroRegisterSessionId=sessionId;
  stopKiroRegisterPoll();
  pollKiroRegisterStatus();
  kiroRegisterPollTimer=setInterval(pollKiroRegisterStatus, 2000);
}

function showRegisterPanel(){
  stopKiroRegisterPoll();
  kiroRegisterSessionId=null;
  $('#registerPanel').style.display='block';
  $('#registerEmail').value='';
  $('#registerName').value='';
  $('#registerPassword').value='';
  $('#registerMailboxProvider').value='';
  $('#registerMailboxConfig').value='';
  $('#registerProxy').value='';
  $('#registerOtpTimeout').value='120';
  $('#registerOtp').value='';
  $('#registerOtpSection').style.display='none';
  $('#registerVerifyBtn').style.display='none';
  $('#registerStartBtn').disabled=false;
  $('#registerVerifyBtn').disabled=false;
  showRegisterPasswordHint('');
  setRegisterStatus('');
  renderRegisterLogs([]);
  updateRegisterMailboxFields();
}

async function startKiroRegister(){
  const email=$('#registerEmail').value.trim();
  const name=$('#registerName').value.trim();
  const password=$('#registerPassword').value.trim();
  const mailboxProvider=$('#registerMailboxProvider').value.trim();
  const proxy=$('#registerProxy').value.trim();
  const otpTimeout=parseInt($('#registerOtpTimeout').value.trim(),10)||120;
  let mailboxConfig=null;

  if(!mailboxProvider && !email){
    alert('请输入邮箱');
    return;
  }

  if(mailboxProvider){
    const rawConfig=$('#registerMailboxConfig').value.trim();
    try{
      mailboxConfig=rawConfig?JSON.parse(rawConfig):{};
    }catch(e){
      alert('邮箱服务配置 JSON 格式不正确：'+e.message);
      return;
    }
  }

  stopKiroRegisterPoll();
  kiroRegisterSessionId=null;
  $('#registerOtp').value='';
  $('#registerOtpSection').style.display='none';
  $('#registerVerifyBtn').style.display='none';
  $('#registerStartBtn').disabled=true;
  $('#registerVerifyBtn').disabled=true;
  showRegisterPasswordHint('');
  renderRegisterLogs([]);
  setRegisterStatus(mailboxProvider?'正在创建邮箱并启动注册任务...':'正在启动注册并发送验证码...');

  try{
    const r=await fetch('/api/kiro/register/start',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        email,
        name,
        password,
        proxy,
        mailbox_provider:mailboxProvider||null,
        mailbox_config:mailboxConfig,
        otp_timeout:otpTimeout
      })
    });
    const d=await r.json();
    if(!d.ok){
      $('#registerStartBtn').disabled=false;
      setRegisterStatus(d.error||'注册启动失败', 'var(--error)');
      renderRegisterLogs(d.logs||[]);
      return;
    }
    applyKiroRegisterState(d);
    startKiroRegisterPoll(d.session_id);
  }catch(e){
    $('#registerStartBtn').disabled=false;
    $('#registerVerifyBtn').disabled=false;
    setRegisterStatus('注册启动失败：'+e.message, 'var(--error)');
  }
}

async function verifyKiroRegister(){
  const otp=$('#registerOtp').value.trim();
  if(!kiroRegisterSessionId){
    alert('请先开始注册');
    return;
  }
  if(!otp){
    alert('请输入验证码');
    return;
  }

  $('#registerVerifyBtn').disabled=true;
  setRegisterStatus('正在校验验证码并添加账号...');

  try{
    const r=await fetch('/api/kiro/register/verify',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({session_id:kiroRegisterSessionId,otp})
    });
    const d=await r.json();
    applyKiroRegisterState(d);
    if(d.ok){
      kiroRegisterSessionId=null;
      stopKiroRegisterPoll();
      setTimeout(()=>{$('#registerPanel').style.display='none';loadAccounts();},1500);
    }else{
      startKiroRegisterPoll(kiroRegisterSessionId);
    }
  }catch(e){
    $('#registerVerifyBtn').disabled=false;
    setRegisterStatus('验证码校验失败：'+e.message, 'var(--error)');
    startKiroRegisterPoll(kiroRegisterSessionId);
  }
}

async function cancelKiroRegister(){
  stopKiroRegisterPoll();
  if(kiroRegisterSessionId){
    try{
      await fetch('/api/kiro/register/cancel',{
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({session_id:kiroRegisterSessionId})
      });
    }catch(e){}
  }
  kiroRegisterSessionId=null;
  $('#registerPanel').style.display='none';
}

function showManualAdd(){
  $('#manualAddPanel').style.display='block';
  $('#manualName').value='';
  $('#manualAccessToken').value='';
  $('#manualRefreshToken').value='';
}

async function submitManualToken(){
  const name=$('#manualName').value||'手动添加账号';
  const accessToken=$('#manualAccessToken').value.trim();
  const refreshToken=$('#manualRefreshToken').value.trim();
  if(!accessToken){alert('请输入 Access Token');return;}
  try{
    const r=await fetch('/api/accounts/manual',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({name,access_token:accessToken,refresh_token:refreshToken})
    });
    const d=await r.json();
    if(d.ok){
      alert('添加成功');
      $('#manualAddPanel').style.display='none';
      loadAccounts();
    }else{
      alert(d.detail||'添加失败');
    }
  }catch(e){alert('添加失败: '+e.message)}
}

// 导出账号
async function exportAccounts(){
  try{
    const r=await fetch('/api/accounts/export');
    const d=await r.json();
    if(!d.ok){alert('导出失败');return;}
    const blob=new Blob([JSON.stringify(d,null,2)],{type:'application/json'});
    const url=URL.createObjectURL(blob);
    const a=document.createElement('a');
    a.href=url;
    a.download='kiro-accounts-'+new Date().toISOString().slice(0,10)+'.json';
    a.click();
  }catch(e){alert('导出失败: '+e.message)}
}

// 导入账号
function importAccounts(){
  const input=document.createElement('input');
  input.type='file';
  input.accept='.json';
  input.onchange=async(e)=>{
    const file=e.target.files[0];
    if(!file)return;
    try{
      const text=await file.text();
      const data=JSON.parse(text);
      const r=await fetch('/api/accounts/import',{
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify(data)
      });
      const d=await r.json();
      if(d.ok){
        alert(`导入成功: ${d.imported} 个账号`+(d.errors?.length?`\n错误: ${d.errors.join(', ')}`:''));
        loadAccounts();
      }else{
        alert('导入失败');
      }
    }catch(e){alert('导入失败: '+e.message)}
  };
  input.click();
}

// Kiro 在线登录
let loginPollTimer=null;
let selectedBrowser='default';
let kiroRegisterSessionId=null;
let kiroRegisterPollTimer=null;

async function showLoginOptions(){
  try{
    const r=await fetch('/api/browsers');
    const d=await r.json();
    const browsers=d.browsers||[];
    if(browsers.length>0){
      $('#browserList').innerHTML=browsers.map(b=>`
        <button class="${b.id==='default'?'':'secondary'} small" onclick="selectBrowser('${b.id}',this)" data-browser="${b.id}">${b.name}</button>
      `).join('');
    }
    selectedBrowser='default';
    $('#loginOptions').style.display='block';
  }catch(e){
    $('#loginOptions').style.display='block';
  }
}

function selectBrowser(id,btn){
  selectedBrowser=id;
  $$('#browserList button').forEach(b=>b.classList.add('secondary'));
  btn.classList.remove('secondary');
}

async function startSocialLogin(provider){
  const incognito=$('#incognitoMode')?.checked||false;
  $('#loginOptions').style.display='none';
  try{
    const r=await fetch('/api/kiro/social/start',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({provider,browser:selectedBrowser,incognito})
    });
    const d=await r.json();
    if(!d.ok){alert('启动登录失败: '+d.error);return;}
    showSocialLoginPanel(d.provider);
  }catch(e){alert('启动登录失败: '+e.message)}
}

function showSocialLoginPanel(provider){
  $('#loginPanel').style.display='block';
  $('#loginContent').innerHTML=`
    <div style="text-align:center;padding:1rem">
      <p style="margin-bottom:1rem">正在使用 ${provider} 登录...</p>
      <p style="color:var(--muted);font-size:0.875rem">请在浏览器中完成授权</p>
      <p style="color:var(--muted);font-size:0.875rem;margin-top:1rem">授权完成后，请将浏览器地址栏中的完整 URL 粘贴到下方：</p>
      <input type="text" id="callbackUrl" placeholder="粘贴回调 URL..." style="width:100%;margin-top:0.5rem">
      <button onclick="handleSocialCallback()" style="margin-top:0.5rem">提交</button>
      <p style="color:var(--muted);font-size:0.75rem;margin-top:0.5rem" id="loginStatus"></p>
    </div>
  `;
}

async function handleSocialCallback(){
  const url=$('#callbackUrl').value;
  if(!url){alert('请粘贴回调 URL');return;}
  try{
    const urlObj=new URL(url);
    const code=urlObj.searchParams.get('code');
    const state=urlObj.searchParams.get('state');
    if(!code||!state){alert('无效的回调 URL');return;}
    $('#loginStatus').textContent='正在交换 Token...';
    const r=await fetch('/api/kiro/social/exchange',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({code,state})
    });
    const d=await r.json();
    if(d.ok&&d.completed){
      $('#loginStatus').textContent='✅ '+d.message;
      $('#loginStatus').style.color='var(--success)';
      setTimeout(()=>{$('#loginPanel').style.display='none';loadAccounts();},1500);
    }else{
      $('#loginStatus').textContent='❌ '+(d.error||'登录失败');
      $('#loginStatus').style.color='var(--error)';
    }
  }catch(e){alert('处理回调失败: '+e.message)}
}

async function startAwsLogin(){
  $('#loginOptions').style.display='none';
  startKiroLogin(selectedBrowser);
}

async function startKiroLogin(browser='default'){
  const incognito=$('#incognitoMode')?.checked||false;
  try{
    const r=await fetch('/api/kiro/login/start',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({browser,incognito})
    });
    const d=await r.json();
    if(!d.ok){alert('启动登录失败: '+d.error);return;}
    showLoginPanel(d);
    startLoginPoll();
  }catch(e){alert('启动登录失败: '+e.message)}
}

function showLoginPanel(data){
  $('#loginPanel').style.display='block';
  $('#loginContent').innerHTML=`
    <div style="text-align:center;padding:1rem">
      <p style="margin-bottom:1rem">请在浏览器中完成 AWS Builder ID 授权：</p>
      <div style="font-size:2rem;font-weight:bold;letter-spacing:0.5rem;padding:1rem;background:var(--bg);border-radius:8px;margin-bottom:1rem">${data.user_code}</div>
      <p style="margin-bottom:1rem">
        <a href="${data.verification_uri}" target="_blank" style="color:var(--info);text-decoration:underline">点击打开授权页面</a>
        <button class="secondary small" style="margin-left:0.5rem" onclick="copy('${data.verification_uri}')">复制链接</button>
      </p>
      <p style="color:var(--muted);font-size:0.875rem">授权码有效期: ${Math.floor(data.expires_in/60)} 分钟</p>
      <p style="color:var(--muted);font-size:0.875rem;margin-top:0.5rem" id="loginStatus">等待授权...</p>
    </div>
  `;
}

function startLoginPoll(){
  if(loginPollTimer)clearInterval(loginPollTimer);
  loginPollTimer=setInterval(pollLogin,3000);
}

async function pollLogin(){
  try{
    const r=await fetch('/api/kiro/login/poll');
    const d=await r.json();
    if(!d.ok){$('#loginStatus').textContent='错误: '+d.error;stopLoginPoll();return;}
    if(d.completed){
      $('#loginStatus').textContent='✅ 登录成功！';
      $('#loginStatus').style.color='var(--success)';
      stopLoginPoll();
      setTimeout(()=>{$('#loginPanel').style.display='none';loadAccounts();},1500);
    }
  }catch(e){$('#loginStatus').textContent='轮询失败: '+e.message}
}

function stopLoginPoll(){
  if(loginPollTimer){clearInterval(loginPollTimer);loginPollTimer=null;}
}

async function cancelKiroLogin(){
  stopLoginPoll();
  await fetch('/api/kiro/login/cancel',{method:'POST'});
  $('#loginPanel').style.display='none';
}

// Flow Monitor
async function loadFlowStats(){
  try{
    const r=await fetch('/api/flows/stats');
    const d=await r.json();
    $('#flowStatsGrid').innerHTML=`
      <div class="stat-item"><div class="stat-value">${d.total_flows}</div><div class="stat-label">${_('flows.totalRequests')}</div></div>
      <div class="stat-item"><div class="stat-value">${d.completed}</div><div class="stat-label">${_('flows.completed')}</div></div>
      <div class="stat-item"><div class="stat-value">${d.errors}</div><div class="stat-label">${_('flows.error')}</div></div>
      <div class="stat-item"><div class="stat-value">${d.error_rate}</div><div class="stat-label">${_('flows.errorRate')}</div></div>
      <div class="stat-item"><div class="stat-value">${d.avg_duration_ms.toFixed(0)}ms</div><div class="stat-label">${_('flows.avgLatency')}</div></div>
      <div class="stat-item"><div class="stat-value">${d.total_tokens_in}</div><div class="stat-label">${_('flows.inputTokens')}</div></div>
      <div class="stat-item"><div class="stat-value">${d.total_tokens_out}</div><div class="stat-label">${_('flows.outputTokens')}</div></div>
    `;
  }catch(e){console.error(e)}
}

async function loadFlows(){
  try{
    const protocol=$('#flowProtocol').value;
    const state=$('#flowState').value;
    const search=$('#flowSearch').value;
    let url='/api/flows?limit=50';
    if(protocol)url+=`&protocol=${protocol}`;
    if(state)url+=`&state=${state}`;
    if(search)url+=`&search=${encodeURIComponent(search)}`;
    const r=await fetch(url);
    const d=await r.json();
    if(!d.flows||d.flows.length===0){
      $('#flowList').innerHTML='<p style="color:var(--muted)">'+_('flows.noRecords')+'</p>';
      return;
    }
    $('#flowList').innerHTML=d.flows.map(f=>{
      const stateBadge={completed:'success',error:'error',streaming:'info',pending:'warn'}[f.state]||'info';
      const stateTextMap={completed:_('flows.completed'),error:_('flows.error'),streaming:_('flows.streaming'),pending:_('flows.pending')};
      const stateText=stateTextMap[f.state]||f.state;
      const time=new Date(f.timing.created_at*1000).toLocaleTimeString();
      const duration=f.timing.duration_ms?f.timing.duration_ms.toFixed(0)+'ms':'-';
      const model=f.request?.model||'-';
      const tokens=f.response?.usage?(f.response.usage.input_tokens+'/'+f.response.usage.output_tokens):'-';
      return `
        <div style="display:flex;justify-content:space-between;align-items:center;padding:0.75rem;border:1px solid var(--border);border-radius:6px;margin-bottom:0.5rem;cursor:pointer" onclick="viewFlow('${f.id}')">
          <div style="flex:1">
            <div style="display:flex;align-items:center;gap:0.5rem">
              <span class="badge ${stateBadge}">${stateText}</span>
              <span style="font-weight:500">${model}</span>
              ${f.bookmarked?'<span style="color:var(--warn)">★</span>':''}
            </div>
            <div style="color:var(--muted);font-size:0.75rem;margin-top:0.25rem">
              ${time} · ${duration} · ${tokens} tokens · ${f.protocol}
            </div>
          </div>
          <button class="secondary small" onclick="event.stopPropagation();toggleBookmark('${f.id}',${!f.bookmarked})">${f.bookmarked?_('flows.unbookmark'):_('flows.bookmark')}</button>
        </div>
      `;
    }).join('');
  }catch(e){console.error(e)}
}

async function viewFlow(id){
  try{
    const r=await fetch('/api/flows/'+id);
    const f=await r.json();
    let html=`<div style="margin-bottom:1rem"><strong>ID:</strong> ${f.id}<br><strong>协议:</strong> ${f.protocol}<br><strong>状态:</strong> ${f.state}<br><strong>时间:</strong> ${new Date(f.timing.created_at*1000).toLocaleString()}<br><strong>延迟:</strong> ${f.timing.duration_ms?f.timing.duration_ms.toFixed(0)+'ms':'N/A'}</div>`;
    if(f.request){
      html+=`<h4 style="margin-bottom:0.5rem">请求</h4><div style="margin-bottom:1rem"><strong>模型:</strong> ${f.request.model}<br><strong>流式:</strong> ${f.request.stream?'是':'否'}</div>`;
    }
    if(f.response){
      html+=`<h4 style="margin-top:1rem;margin-bottom:0.5rem">响应</h4><div><strong>状态码:</strong> ${f.response.status_code}<br><strong>Token:</strong> ${f.response.usage?.input_tokens||0} in / ${f.response.usage?.output_tokens||0} out</div>`;
    }
    if(f.error){
      html+=`<h4 style="margin-top:1rem;margin-bottom:0.5rem;color:var(--error)">错误</h4><div><strong>类型:</strong> ${f.error.type}<br><strong>消息:</strong> ${f.error.message}</div>`;
    }
    $('#flowDetailContent').innerHTML=html;
    $('#flowDetail').style.display='block';
  }catch(e){alert('获取详情失败: '+e.message)}
}

async function toggleBookmark(id,bookmarked){
  await fetch('/api/flows/'+id+'/bookmark',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({bookmarked})});
  loadFlows();
}

async function exportFlows(){
  try{
    const r=await fetch('/api/flows/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({format:'json'})});
    const d=await r.json();
    const blob=new Blob([d.content],{type:'application/json'});
    const url=URL.createObjectURL(blob);
    const a=document.createElement('a');
    a.href=url;
    a.download='flows_'+new Date().toISOString().slice(0,10)+'.json';
    a.click();
  }catch(e){alert('导出失败: '+e.message)}
}

// 设置页面

// 策略警告信息 - 使用 i18n
function getStrategyWarnings() {
  return {
    error_retry: {
      title: _('warning.errorRetry.title'),
      message: _('warning.errorRetry.message')
    },
    auto_truncate: {
      title: _('warning.autoTruncate.title'),
      message: _('warning.autoTruncate.message')
    },
    smart_summary: {
      title: _('warning.smartSummary.title'),
      message: _('warning.smartSummary.message')
    },
    pre_estimate: {
      title: _('warning.preEstimate.title'),
      message: _('warning.preEstimate.message')
    }
  };
}

function onStrategyChange(strategy, checked) {
  const strategyWarnings = getStrategyWarnings();
  if (!checked && strategyWarnings[strategy]) {
    const warning = strategyWarnings[strategy];
    const confirmed = confirm(warning.title + '\n\n' + warning.message.replace(/<[^>]+>/g, ''));
    if (!confirmed) {
      // 用户取消，恢复勾选
      if (strategy === 'error_retry') $('#strategyErrorRetry').checked = true;
      else if (strategy === 'auto_truncate') $('#strategyAutoTruncate').checked = true;
      else if (strategy === 'smart_summary') $('#strategySmartSummary').checked = true;
      else if (strategy === 'pre_estimate') $('#strategyPreEstimate').checked = true;
      return;
    }
  }
  // 显示/隐藏摘要选项
  $('#summaryOptions').style.display = $('#strategySmartSummary').checked ? 'block' : 'none';
  updateHistoryConfig();
}

async function loadHistoryConfig(){
  try{
    const r=await fetch('/api/settings/history');
    const d=await r.json();
    // 默认启用错误重试
    const strategies = d.strategies || ['error_retry'];
    $('#strategyAutoTruncate').checked=strategies.includes('auto_truncate');
    $('#strategySmartSummary').checked=strategies.includes('smart_summary');
    $('#strategyErrorRetry').checked=strategies.includes('error_retry');
    $('#strategyPreEstimate').checked=strategies.includes('pre_estimate');
    $('#maxMessages').value=d.max_messages||30;
    $('#maxChars').value=d.max_chars||150000;
    $('#retryMaxMessages').value=d.retry_max_messages||20;
    $('#maxRetries').value=d.max_retries||2;
    $('#summaryKeepRecent').value=d.summary_keep_recent||10;
    $('#summaryThreshold').value=d.summary_threshold||100000;
    $('#summaryCacheEnabled').checked=d.summary_cache_enabled!==false;
    $('#summaryCacheDeltaMessages').value=d.summary_cache_min_delta_messages||3;
    $('#summaryCacheDeltaChars').value=d.summary_cache_min_delta_chars||4000;
    $('#summaryCacheMaxAge').value=d.summary_cache_max_age_seconds||180;
    $('#addWarningHeader').checked=d.add_warning_header!==false;
    // 显示/隐藏摘要选项
    $('#summaryOptions').style.display=$('#strategySmartSummary').checked?'block':'none';
  }catch(e){console.error('加载配置失败:',e)}
}

async function updateHistoryConfig(){
  const strategies=[];
  if($('#strategyAutoTruncate').checked)strategies.push('auto_truncate');
  if($('#strategySmartSummary').checked)strategies.push('smart_summary');
  if($('#strategyErrorRetry').checked)strategies.push('error_retry');
  if($('#strategyPreEstimate').checked)strategies.push('pre_estimate');
  if(strategies.length===0)strategies.push('none');
  // 显示/隐藏摘要选项
  $('#summaryOptions').style.display=$('#strategySmartSummary').checked?'block':'none';
  const config={
    strategies,
    max_messages:parseInt($('#maxMessages').value)||30,
    max_chars:parseInt($('#maxChars').value)||150000,
    retry_max_messages:parseInt($('#retryMaxMessages').value)||15,
    max_retries:parseInt($('#maxRetries').value)||2,
    summary_keep_recent:parseInt($('#summaryKeepRecent').value)||10,
    summary_threshold:parseInt($('#summaryThreshold').value)||100000,
    summary_cache_enabled:$('#summaryCacheEnabled').checked,
    summary_cache_min_delta_messages:parseInt($('#summaryCacheDeltaMessages').value)||3,
    summary_cache_min_delta_chars:parseInt($('#summaryCacheDeltaChars').value)||4000,
    summary_cache_max_age_seconds:parseInt($('#summaryCacheMaxAge').value)||180,
    add_warning_header:$('#addWarningHeader').checked
  };
  try{
    await fetch('/api/settings/history',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(config)});
  }catch(e){console.error('保存配置失败:',e)}
}

// 限速配置
async function loadRateLimitConfig(){
  try{
    const r=await fetch('/api/settings/rate-limit');
    const d=await r.json();
    $('#rateLimitEnabled').checked=d.enabled;
    $('#minRequestInterval').value=d.min_request_interval||0.5;
    $('#maxRequestsPerMinute').value=d.max_requests_per_minute||60;
    $('#globalMaxRequestsPerMinute').value=d.global_max_requests_per_minute||120;
    $('#quotaCooldownSeconds').value=d.quota_cooldown_seconds||30;
    // 更新统计
    const stats=d.stats||{};
    $('#rateLimitStats').innerHTML=`
      <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:0.5rem">
        <span>${_('settings.status')}: <span class="badge ${d.enabled?'success':'warn'}">${d.enabled?_('common.enabled'):_('common.disabled')}</span></span>
        <span>${_('settings.globalRPM')}: ${stats.global_rpm||0}</span>
        <span>${_('settings.cooldownLabel')}: ${d.enabled?(d.quota_cooldown_seconds||30)+_('time.seconds'):_('common.disabled')}</span>
      </div>
    `;
  }catch(e){console.error('Load rate limit config failed:',e)}
}

async function updateRateLimitConfig(){
  const config={
    enabled:$('#rateLimitEnabled').checked,
    min_request_interval:parseFloat($('#minRequestInterval').value)||0.5,
    max_requests_per_minute:parseInt($('#maxRequestsPerMinute').value)||60,
    global_max_requests_per_minute:parseInt($('#globalMaxRequestsPerMinute').value)||120,
    quota_cooldown_seconds:parseInt($('#quotaCooldownSeconds').value)||30
  };
  try{
    await fetch('/api/settings/rate-limit',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(config)});
    loadRateLimitConfig();
  }catch(e){console.error('Save rate limit config failed:',e)}
}

// 页面加载时加载设置
loadHistoryConfig();
loadRateLimitConfig();
