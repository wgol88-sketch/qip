// node render.cjs                 -> all frames (WORKERS=4)
// node render.cjs still 3.5 12 .. -> stills into build/still
const {chromium}=require('playwright'),http=require('http'),fs=require('fs'),path=require('path');
const root=__dirname,FPS=30,a=process.argv.slice(2),still=a[0]=='still';
const srv=http.createServer((q,s)=>{const f=path.join(root,decodeURIComponent(q.url.split('?')[0]));if(!f.startsWith(root)||!fs.existsSync(f)){s.writeHead(404);return s.end()}s.writeHead(200,{'content-type':f.endsWith('.html')?'text/html':f.endsWith('.js')?'text/javascript':'application/json'});fs.createReadStream(f).pipe(s)});
srv.listen(0,'127.0.0.1',async()=>{const port=srv.address().port,dir=path.join(root,'build',still?'still':'frames');fs.mkdirSync(dir,{recursive:true});
 const D=JSON.parse(fs.readFileSync(root+'/build/timeline.json')).duration;
 const jobs=still?a.slice(1).map(t=>[+t,`${(+t).toFixed(2).padStart(6,'0')}.jpg`]):Array.from({length:Math.ceil(D*FPS)},(_,i)=>[i/FPS,`${String(i).padStart(5,'0')}.jpg`]);
 let n=0,t0=Date.now();const total=jobs.length;
 await Promise.all(Array.from({length:Math.min(total,+process.env.WORKERS||4)},async()=>{const b=await chromium.launch({args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}),pg=await b.newPage();pg.on('pageerror',e=>console.log('ERR',e.message));pg.on('console',m=>{if(m.type()=='error')console.log(m.text())});
  await pg.goto(`http://127.0.0.1:${port}/scene.html`);await pg.waitForFunction('window.ready',null,{timeout:60000});
  for(let j;j=jobs.shift();){const u=await pg.evaluate(t=>window.renderAt(t),j[0]);fs.writeFileSync(path.join(dir,j[1]),Buffer.from(u.split(',')[1],'base64'));if(++n%100==0||n==total)console.log(n,'/',total,((Date.now()-t0)/1000).toFixed(0)+'s')}
  await b.close()}));srv.close()});
