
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
