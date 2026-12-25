const {JSDOM,VirtualConsole}=require('jsdom');
const fs=require('node:fs'), path=require('node:path'),{strict:assert}=require('node:assert');
const [base,token,example,fixture,output]=process.argv.slice(2);
(async()=>{
 const vc=new VirtualConsole(),err=[];vc.on('jsdomError',e=>err.push(e.message));
 const dom=new JSDOM(fs.readFileSync('renderrescue/static/index.html','utf8'),{url:base+'/#token='+token,runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:vc});
 let w=dom.window,doc=w.document,$=id=>doc.getElementById(id),scanCount=0,chosen=null;
 Object.defineProperty(w.navigator,'language',{value:'en-US',configurable:true});
 w.fetch=async(u,o)=>{if(u==='/api/choose'&&chosen)return {ok:true,json:async()=>({path:chosen})};if(u==='/api/scan')scanCount++;return fetch(new URL(u,base),{...o,headers:{...o.headers,Origin:base}})};
 const si=w.setInterval.bind(w);w.setInterval=(f,ms)=>si(f,ms===30000?250:ms);
 w.eval(fs.readFileSync('renderrescue/static/app.js','utf8'));
 async function until(f,name,seconds=40){let end=Date.now()+seconds*1000;while(Date.now()<end){if(f())return;await new Promise(r=>setTimeout(r,60))}throw Error(name+' timed out: '+$('message').textContent+', '+$('resultText').textContent+', '+$('jobDetail').textContent)}
 function fill(id,value){$(id).value=value;$(id).dispatchEvent(new w.Event('input',{bubbles:true}))}
 function idle(){return doc.body.getAttribute('aria-busy')==='false'}
 $('demo').click();await until(()=>idle()&&$('good').textContent==='64'&&!$('still').hidden,'demo');
 console.log('demo, thumbnail:', $('ranges').textContent,$('eta').textContent,$('still').src.length);assert($('ranges').textContent.includes('57-59'));
 doc.querySelector('#grid button[data-status="missing"]').click();assert.equal($('frameStatus').textContent,'Missing');
 $('lang').click();assert.equal($('frameStatus').textContent,'缺失');$('lang').click();
 $('watch').click();await until(()=>scanCount>0&&idle(),'watch');$('watch').click();assert(!$('watch').checked);
 fill('output',output);$('preview').click();await until(()=>idle()&&!$('result').hidden&&$('resultText').textContent.includes('18 output frames'),'prefix MP4');assert(fs.existsSync(output));console.log('preview:', $('resultText').textContent);
 fill('folder',fixture);assert($('inspection').hidden);assert(!$('watch').checked);
 fill('pattern','shot_####.png');fill('start',1);fill('end',12);fill('width','');fill('height','');fill('settle_seconds',0);
 $('scanform').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await until(()=>idle()&&$('good').textContent==='7','fixture scan');
 $('tabPlan').click();fill('project',example);fill('device','CPU');fill('reserve',0);$('plan').click();await until(()=>idle()&&!$('approveBox').hidden,'project plan');
 console.log('plan:', $('resultText').textContent);assert($('apply').disabled);$('ackPlan').click();assert(!$('apply').disabled);
 // Simulate the optional OS picker returning a different path (not available on the headless host).
 chosen=example+'.changed';doc.querySelector('[data-pick="project"]').click();await until(()=>idle()&&$('project').value===chosen,'native picker invalidation');assert($('approveBox').hidden&&$('apply').disabled);chosen=null;
 fill('project',example);$('plan').click();await until(()=>idle()&&!$('approveBox').hidden,'second plan');
 $('ackPlan').click();$('apply').click();await until(()=>!$('jobBox').hidden&&$('jobDetail').textContent.includes('Original damaged files are unchanged'),'render apply',120);
 console.log('apply:', $('jobDetail').textContent);assert($('jobDetail').textContent.includes('shot_0004.png'));assert($('inspection').hidden);assert(fs.existsSync(path.join(fixture,'shot_0012.png')));
 assert.deepEqual(err,[]);console.log('DOM interactions OK; this harness does not validate visual layout.');dom.window.close();
})().catch(e=>{console.error(e);process.exit(1)});
