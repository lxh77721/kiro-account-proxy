const X={
  tempmail_lol:{
    help:'TempMail.lol 会自动创建邮箱。可选填写 domain / prefix，避免随机域名收不到 Kiro 验证码。',
    example:'{\n  "domain": "tohal.org",\n  "prefix": "kirotest"\n}'
  },
  duckmail:{
    help:'必填字段：api_url、provider_url、bearer。',
    example:'{\n  "api_url": "https://your-duckmail-gateway",\n  "provider_url": "https://api.mail.tm",\n  "bearer": "your-token"\n}'
  },
