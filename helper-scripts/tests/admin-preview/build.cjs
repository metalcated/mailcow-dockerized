// Build on the developer machine. Only the new output directory goes to staging.
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {editors} = require('./samples.cjs');
const web = path.resolve(__dirname,'../../../data/web');
const fixture = path.resolve(__dirname,'../admin_ui_fixture.php');
const icon = fs.readFileSync(process.argv[2]);
if (icon.toString('hex',0,8) !== '89504e470d0a1a0a') throw Error('Expected a PNG icon');
const dir = fs.mkdtempSync(path.join(require('node:os').tmpdir(),'mc-ui-'));
const assets = path.join(dir,'public');
fs.mkdirSync(assets);
fs.mkdirSync(path.join(dir,'views'));
fs.writeFileSync(path.join(assets,'gn.png'),icon);
for (const file of ['server.cjs','samples.cjs']) fs.copyFileSync(path.join(__dirname,file),path.join(dir,file));
for (const file of ['preview.js','preview.css']) fs.copyFileSync(path.join(__dirname,file),path.join(assets,file));
for (const file of ['css/themes/mailcow-darkmode.css','img/yubi.ico','img/rspamd_logo_dark.png','img/rspamd_logo_light.png',
  ...fs.readdirSync(path.join(web,'fonts')).filter(f=>/\.woff2?$/.test(f)).map(f=>'fonts/'+f)]) {
  fs.mkdirSync(path.dirname(path.join(assets,file)),{recursive:true});
  fs.copyFileSync(path.join(web,file),path.join(assets,file));
}

const views = {};
function build(role,page,record) {
  const site = page === 'domainadmin' ? 'user' : page;
  const render = (ext=[])=>execFileSync('php',['-d','error_reporting=8191',fixture,page,role,'both',...ext],{
    env:{...process.env,MC_UI_PREVIEW:'1',MC_UI_RECORD:JSON.stringify(record || {})},
    maxBuffer:8*1024*1024
  });
  for (const ext of ['css','js']) {
    const file = path.join(assets,site+'.'+ext);
    if (!fs.existsSync(file)) fs.writeFileSync(file,render([ext]));
  }
  const route = record ? '/edit/'+record.type+'/'+record.key : '/'+site;
  const html = render().toString().replace('/test.js','/'+site+'.js').replace('/test.css','/'+site+'.css')
    .replace('</head>','<link rel="stylesheet" href="/preview.css"></head>')
    .replace('</body>','<script src="/preview.js"></script></body>')
    .replace(/<input\b(?=[^>]*\b(?:type="password"|id="login_user"))/gi,'<input disabled');
  const file = Object.keys(views).length+'.html';
  fs.writeFileSync(path.join(dir,'views',file),html);
  views[role+':'+route] = file;
}
for (const role of ['admin','domainadmin','user']) {
  for (const page of role==='admin' ? ['debug','queue','admin'] : [role]) build(role,page);
  build(role,'quarantine');
  if (role==='user') continue;
  build(role,'mailbox');
  for (const record of editors) build(role,'edit',record);
}
for (const page of ['index','reset-password']) build('',page);
fs.writeFileSync(path.join(dir,'views.json'),JSON.stringify(views));
console.log(dir);
