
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
