// Shared by the offline browser checks and the isolated review server.
const mailboxes = ['Accounts','Billing','Helpdesk','Operations','Reports','Sales','Support'].map((name,i)=>{
  const percent = [34,52,94,78,0,26,48][i];
  const login = 1797523520 - i*1234;
  return {name,username:name.toLowerCase()+'@example.org',domain:'example.org',active:[1,1,1,1,0,2,1][i],
    messages:1048+139*i,quota:10737418240,quota_used:Math.floor(10737418240*percent/100),
    max_quota_for_mbox:21474836480,percent_in_use:percent,percent_class:percent>=90?'danger':percent>=75?'warning':'success',tags:[],
    last_imap_login:login,last_smtp_login:login-702,last_sso_login:login-1372,
    attributes:{passwd_update:'2026-11-11 13:00:00',imap_access:1,smtp_access:1,sieve_access:1,
      sogo_access:1,quarantine_notification:'daily',quarantine_category:'reject'}};
});

const aliases = ['invoices','info','team'].map((name,i)=>({
  id:i+1,address:name+'@example.org',goto:mailboxes[i+1].username,active:1,
  domain:'example.org',public_comment:null,private_comment:null,sogo_visible:1
}));
const domains = [{
  domain_name:'example.org',domain_h_name:'example.org',description:'Sample domain',
  aliases_in_domain:aliases.length,max_num_aliases_for_domain:100,
  mboxes_in_domain:mailboxes.length,max_num_mboxes_for_domain:25,
  quota_used_in_domain:mailboxes.length*10737418240,max_quota_for_domain:107374182400,
  bytes_total:mailboxes.reduce((n,row)=>n+row.quota_used,0),
  msgs_total:mailboxes.reduce((n,row)=>n+row.messages,0),
  def_quota_for_mbox:10737418240,max_quota_for_mbox:21474836480,domain_admins:['manager'],
  active:1,backupmx:0,tags:[],rl:null,gal:1
}];
const editors = [
  ...domains.map(row=>({type:'domain',key:row.domain_name,row})),
  ...aliases.map(row=>({type:'alias',key:row.id,row})),
  ...mailboxes.map(row=>({type:'mailbox',key:row.username,row}))
];

function table(params,rows) {
  const search = (params.get('search[value]') || '').toLowerCase();
  const data = rows.filter(row=>Object.values(row).some(v=>typeof v==='string' && v.toLowerCase().includes(search)));
  const col = params.get('columns['+params.get('order[0][column]')+'][data]');
  const dir = params.get('order[0][dir]') === 'desc' ? -1 : 1;
  if (col && data.length && Object.hasOwn(data[0],col)) {
    data.sort((a,b)=>dir*String(a[col]).localeCompare(String(b[col]),'en',{numeric:true}));
  }
  const start = Math.max(0,Number(params.get('start')) || 0);
  const size = Number(params.get('length'));
  return {draw:Number(params.get('draw')),recordsTotal:rows.length,recordsFiltered:data.length,
    data:data.slice(start,size>0?start+size:undefined)};
}

function sample(url) {
  const key = url.pathname;
  if (key === '/api/v1/get/rspamd/actions') return [['reject',42],['add header',135],['no action',1583]];
  if (key === '/api/v1/get/admin/all') return [{username:'operator',active:1,tfa_active:1}];
  if (key === '/api/v1/get/mailq/all') return ['Billing','Sales'].map((name,i)=>({
    queue_id:'A32F106'+i,queue_name:'deferred',arrival_time:1797522560-300*i,message_size:16088+i*2342,
    sender:name.toLowerCase()+'@example.org',recipients:['team@example.net']
  }));
  if (key.startsWith('/api/v1/get/postcat/')) return 'Sample queued message';
  if (key === '/api/v1/get/quarantine/all') return ['Daily offer','Product newsletter','Subscriber update'].map((subject,i)=>({
    id:30-i,qid:'FA0320'+i,sender:'news@example.net',rcpt:'sales@example.org',subject,created:1797523520-200*i,
    action:i?'add header':'reject',score:i?8:16,notified:1,virus_flag:0
  }));
  if (key === '/inc/ajax/qitem_details.php') return {subject:'Sample message '+Number(url.searchParams.get('id')),
    header_from:'news@example.net',env_from:'news@example.net',text_plain:'Preview text',text_html:'',recipients:[]};
  if (key.startsWith('/api/v1/get/last-login/')) return {ui:{time:null},sasl:[]};
  if (key.startsWith('/api/v1/get/logs/watchdog')) return [{time:1797523520,service:'DNS',lvl:100,hpnow:5,hptotal:5,hpdiff:0}];
  if (key === '/api/v1/get/logs/dovecot') return [
    {time:1797523520,priority:'info',message:'User signed out'},
    {time:1797523420,priority:'err',message:'base64,' + Buffer.from('Sync delayed\n<details> Retrying').toString('base64')}
  ];

  if (key === '/api/v1/get/mailbox/datatables') return table(url.searchParams,mailboxes);
  if (key === '/api/v1/get/domain/datatables') return table(url.searchParams,domains);
  if (key === '/api/v1/get/alias/all') return aliases;
  if (key === '/api/v1/get/domain/example.org') return domains[0];
  if (key.endsWith('/datatables')) return table(url.searchParams,[]);
  return [];
}
module.exports = {sample,editors};
