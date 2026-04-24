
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
