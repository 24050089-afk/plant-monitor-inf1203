// Read-only browser regression: tabs, viewport bounds and unsaved polygon state.
// Run against a local Plant Monitor instance: node tests/dashboard_browser.mjs URL
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {spawn, execFileSync} from 'node:child_process';

const base = new URL(process.argv[2] || 'http://127.0.0.1:8766');
assert(['127.0.0.1', 'localhost'].includes(base.hostname), 'Use a local test server');
const executable = [process.env.CHROME_PATH,
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Google/Chrome/Application/chrome.exe'].find(p => p && fs.existsSync(p));
assert(executable, 'Set CHROME_PATH to Chrome or Edge');
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'plant-dashboard-test-'));
const child = spawn(executable, ['--headless=new', '--no-first-run', '--disable-extensions',
  '--disable-gpu', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'],
  {stdio: 'ignore', windowsHide: true});
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
let ws;
const pending = new Map();
const guard = setTimeout(() => { child.kill(); process.exit(2); }, 60000);
try {
  let port;
  for(let i=0;i<100&&!port;i++) {
    await delay(100);
    try { port=Number(fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0]); } catch {}
  }
  assert(port, 'Browser did not start');
  const version=await (await fetch(`http://127.0.0.1:${port}/json/version`)).json();
  ws=new WebSocket(version.webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true});});
  let serial=0;
  const exceptions=[];
  ws.addEventListener('message',event=>{
    const data=JSON.parse(event.data);
    if(data.id) { pending.get(data.id)?.(data); pending.delete(data.id); }
    if(data.method==='Runtime.exceptionThrown') exceptions.push(data.params.exceptionDetails.text);
  });
  const send=(method,params={},sessionId)=>new Promise(resolve=>{
    const id=++serial;pending.set(id,resolve);ws.send(JSON.stringify({id,method,params,sessionId}));
  });
  const {result:{targetId}}=await send('Target.createTarget',{url:'about:blank'});
  const {result:{sessionId}}=await send('Target.attachToTarget',{targetId,flatten:true});
  const call=async(method,params={})=>{const reply=await send(method,params,sessionId);assert(!reply.error,JSON.stringify(reply.error));return reply.result;};
  const evaluate=async expression=>{
    const reply=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});
    assert(!reply.exceptionDetails,JSON.stringify(reply.exceptionDetails));return reply.result.value;
  };
  await call('Runtime.enable');await call('Page.enable');
  await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
  for(const [width,height] of [[1440,900],[1024,768],[768,1024],[390,844],[320,568]]) {
    await call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<600});
    for(const route of ['/','/learning']) {
      await call('Page.navigate',{url:new URL(route,base).href});
      for(let i=0;i<40;i++) {
        if(await evaluate('document.readyState==="complete" && !!document.querySelector("[role=tablist]")'))break;
        await delay(50);
      }
      await delay(200);
      const tabs=await evaluate('[...document.querySelectorAll("[data-tab]")].map(x=>x.id)');
      // Three orderings catch stale hidden states and repeat-activation bugs.
      for(const order of [tabs,[...tabs].reverse(),[...tabs.slice(1),tabs[0]]]) for(const id of order) {
        await evaluate(`document.getElementById(${JSON.stringify(id)}).click()`);
        await delay(25);
        const state=await evaluate(`(() => {
          const tabs=[...document.querySelectorAll('[role=tab]')];
          const active=tabs.filter(x=>x.getAttribute('aria-selected')==='true');
          const rect=document.getElementById(active[0].dataset.tab).getBoundingClientRect();
          return {selected:active.map(x=>x.id),visible:tabs.filter(x=>!document.getElementById(x.dataset.tab).hidden).length,
            overflow:document.documentElement.scrollWidth>innerWidth+1||document.documentElement.scrollHeight>innerHeight+1,
            bounded:rect.top>=0&&rect.bottom<=innerHeight+1&&rect.left>=0&&rect.right<=innerWidth+1,
            tabsBounded:tabs.every(x=>{const r=x.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight+1&&r.left>=0&&r.right<=innerWidth+1;})};
        })()`);
        if (route==='/' && id==='tab-control') {
          assert(await evaluate('["stationModel","pumpState","nutrientState","fanState"].every(id=>$(id).textContent.length>0)'));
          assert(await evaluate('!!$("nutrientButton") && $("nutrientButton").dataset.action==="nutrient" && $("pumpButton").dataset.action==="pump" && $("nutrientState").textContent.length>0'));
          assert(await evaluate('["pumpButton","fanButton","nutrientButton","offButton"].every(id=>{const b=$(id);return b.offsetWidth>0 && b.scrollWidth<=b.clientWidth+1})'));
        }
        assert.deepEqual(state.selected,[id]);assert.equal(state.visible,1);
        assert(!state.overflow&&state.bounded&&state.tabsBounded,JSON.stringify({width,height,route,id,state}));
      }
      await evaluate(`document.getElementById(${JSON.stringify(tabs[0])}).dispatchEvent(new KeyboardEvent('keydown',{key:'End',bubbles:true}))`);
      assert.equal(await evaluate('document.querySelector("[aria-selected=true]").id'),tabs.at(-1));
      if(route==='/') {
        await evaluate('document.getElementById("tab-observe").click()');await delay(30);
        await evaluate(`window.__controlRequests=[];
          window.__simulationState=null;
          window.__simulationFetch=window.fetch;
          const targets={
            stable:{name:"Điều kiện ổn định",sensor:{temperature_c:27,humidity_pct:64,lux:8400,soil_adc:1886},soil_percent:54,growth_stage:"fruiting",motor:null,title:"Có trái chín",scores:{PUMP:0,FAN:0}},
            "dry-soil":{name:"Đất khô",sensor:{temperature_c:28,humidity_pct:64,lux:8200,soil_adc:3194},soil_percent:22,growth_stage:"fruiting",motor:"pump",title:"Bơm nước được đề xuất trong mô phỏng",scores:{PUMP:72,FAN:0}},
            "hot-air":{name:"Nhiệt độ cao",sensor:{temperature_c:35,humidity_pct:57,lux:12000,soil_adc:2129},soil_percent:48,growth_stage:"flowering",motor:"fan",title:"Quạt được đề xuất trong mô phỏng",scores:{PUMP:0,FAN:70}},
            "humid-air":{name:"Không khí ẩm, cần kiểm tra lá",sensor:{temperature_c:27,humidity_pct:91,lux:6500,soil_adc:1802},soil_percent:56,growth_stage:"vegetative",motor:"fan",title:"Quạt được đề xuất trong mô phỏng",scores:{PUMP:0,FAN:64}},
            "low-light":{name:"Ánh sáng thấp, ảnh mờ",sensor:{temperature_c:26,humidity_pct:70,lux:120,soil_adc:2129},soil_percent:48,growth_stage:"unknown",motor:null,title:"Ảnh chưa đủ rõ",scores:{PUMP:0,FAN:0}},
            "combined-stress":{name:"Đất khô và nóng",sensor:{temperature_c:35,humidity_pct:68,lux:10500,soil_adc:3276},soil_percent:20,growth_stage:"fruiting",motor:"pump",title:"Bơm nước được đề xuất trong mô phỏng",scores:{PUMP:97.5,FAN:70}}
          };
          window.fetch=async(url,options={})=>{
            const path=String(url);
            if(path==="/api/simulation/heartbeat")return new Response(JSON.stringify({ok:true}),{status:200});
            if(path==="/api/simulation/stop"){window.__simulationState=null;return new Response(JSON.stringify({ok:true}),{status:200});}
            if(path==="/api/simulation"){
              const id=JSON.parse(options.body).scenario,scenario=targets[id];
              window.__simulationState={id,scenario};
              return new Response(JSON.stringify({...scenario,id,motor:scenario.motor,
                simulation:{active:true,scenario:id,progress:0,ramp_s:30},
                visual_counts:{},alerts:[{title:scenario.title,message:"Brain scenario output",level:"info"}],
                advice:["Theo dõi môi trường."],scenarios:[],
                management:{scores:scenario.scores,priority:scenario.motor?.toUpperCase()||null}}),
                {status:200,headers:{"Content-Type":"application/json"}});
            }
            if(path.includes("/api/control")){window.__controlRequests.push(JSON.parse(options.body));return new Response(JSON.stringify({ok:true}),{status:200});}
            const response=await window.__simulationFetch(url,options);
            if(path.includes("/api/status")&&window.__simulationState){
              const state=window.__simulationState,base={temperature_c:27,humidity_pct:64,lux:8400,soil_percent:54};
              const target=state.scenario,progress=.5;
              const sensor={temperature_c:(base.temperature_c+target.sensor.temperature_c)/2,
                humidity_pct:(base.humidity_pct+target.sensor.humidity_pct)/2,
                lux:(base.lux+target.sensor.lux)/2,soil_adc:Math.round((1886+target.sensor.soil_adc)/2)};
              const body=await response.json();
              return new Response(JSON.stringify({...body,sensor,soil_percent:(base.soil_percent+target.soil_percent)/2,
                camera:"đang quan sát",frame_id:928,model_loaded:true,image_quality:"normal",
                growth_stage:"vegetative",
                visual_counts:{chili_flower:2,chili_unripe:3,chili_turning:1,chili_ripe:4},ripe_share_pct:50,
                simulation:{active:true,scenario:state.id,progress,ramp_s:30},
                management:{...body.management,priority:target.motor?.toUpperCase()||null,scores:target.scores},
                control:{...body.control,ready:true,mode:"auto",motor_state:"off",requested_motor:"off",remaining_s:0}}),
                {status:200,headers:{"Content-Type":"application/json"}});
            }
            return response;
          };`);
        for(let i=0;i<80&&await evaluate('$("demoToggle").disabled');i++)await delay(25);
        await evaluate('$("demoToggle").click()');
        for(let i=0;i<40&&!await evaluate('presenting');i++)await delay(25);
        assert(await evaluate('presenting && $("devices").inert && $("source").inert && $("snapshot").hidden && $("tour").hidden===false'),
          JSON.stringify(await evaluate('({presenting,simulationBusy,controlBusy,cameraBusy,disabled:$("demoToggle").disabled,liveControl:live?.control,cameraSwitching:live?.camera_switching,devices:$("devices").inert,source:$("source").inert,snapshot:$("snapshot").hidden,tour:$("tour").hidden})')));
        assert(await evaluate('!$("printSimulation") && !$("reportNote") && !$("scenarioPrintReport")'));
        assert(await evaluate('$("simulationNotice").textContent.includes("Camera vẫn trực tiếp")'));
        const simulationCases=await evaluate('[...$("simulationSelect").options].map(option=>option.value).filter(Boolean)');
        assert.deepEqual(simulationCases,["stable","dry-soil","hot-air","humid-air","low-light","combined-stress"]);
        for(const [id,title,expectedMotor] of [
          ["stable","Đang theo dõi môi trường","Chưa có thiết bị cần chạy"],
          ["dry-soil","Bơm nước được Brain đề xuất theo số đo hiện tại","Bơm nước"],
          ["hot-air","Quạt được Brain đề xuất theo số đo hiện tại","Quạt"],
          ["humid-air","Quạt được Brain đề xuất theo số đo hiện tại","Quạt"],
          ["low-light","Đang theo dõi môi trường","Chưa có thiết bị cần chạy"],
          ["combined-stress","Bơm nước được Brain đề xuất theo số đo hiện tại","Bơm nước"]
        ]){
          await evaluate(`(async()=>showSimulation(${JSON.stringify(id)}))()`);
          for(let i=0;i<80&&!await evaluate(`$("simulationStatus").textContent.includes("50%") &&
            window.__simulationState?.id===${JSON.stringify(id)} &&
            $("priorityTitle").textContent===${JSON.stringify(title)}`);i++)await delay(25);
          const shown=await evaluate(`({
            title:$("priorityTitle").textContent,
            lux:$("lux").textContent,
            soil:$("soil").textContent,
            cameraTitle:$("cameraTitle").textContent,
            image:$("cameraImage").src,
            advice:$("simulationAdvice").textContent,
            motor:$("simulationMotor").textContent,
            stage:$("growthStage").textContent,
            flowers:$("flowerCount").textContent,
            ripe:$("ripeCount").textContent,
            status:$("simulationStatus").textContent
          })`);
          assert.equal(shown.title,title);
          assert(/[\d.]+ lx/.test(shown.lux));
          assert(/[\d.]+ %/.test(shown.soil));
          assert.equal(shown.cameraTitle,"Camera trực tiếp");
          assert(!shown.image.includes("/demo/"));
          assert(shown.advice.includes("Brain theo môi trường trực tiếp"));
          assert(shown.motor.includes(expectedMotor),`${id}: ${shown.motor}`);
          assert.equal(shown.stage,"Phát triển lá");
          assert.equal(shown.flowers,"2");
          assert.equal(shown.ripe,"4");
          assert(shown.status.includes("50%")&&shown.status.includes("tự động"));
          assert(await evaluate('live.control.mode==="auto" && live.simulation.active'));
          if(id==="low-light")assert(await evaluate('!$("cameraImage").classList.contains("blur-example")'));
          assert(await evaluate('$("observe").scrollWidth <= $("observe").clientWidth+1'));
        }
        assert.deepEqual(await evaluate('window.__controlRequests'),[],
          "Scenario selection must use auto control, not a separate manual-pulse API call");
        await evaluate(`renderSimulationCamera({...live,camera:"đang quan sát",frame_id:928,image_quality:"normal"})`);
        assert(await evaluate('$("cameraImage").src.includes("/camera.jpg?v=928") && !$("cameraImage").src.includes("/demo/")'),
          'Simulation must retain the normal live camera endpoint');
        await evaluate('$("demoToggle").click()');
        for(let i=0;i<80&&!await evaluate('!presenting && (!live || !live.simulation?.active)');i++)await delay(25);
        assert(await evaluate('!presenting && $("tour").hidden && !$("devices").inert && !$("source").inert && (!live || !live.simulation?.active)'));
        assert((await evaluate('document.querySelector(".camera-view").getBoundingClientRect().height'))>=100,'Camera clipped');
        assert(await evaluate(`(async()=>{
          const s=await request("/api/status");render(s);
          const first=$("alerts").firstChild;render(s);
          return first!==null && $("alerts").firstChild===first;
        })()`),'Unchanged alerts rebuilt');
        assert(await evaluate(`(() => {
          const original=live;
          const alerts=[
            {title:"Đất có thể đang khô",message:"Độ ẩm đất 24%, dưới ngưỡng 30%.",action:"Kiểm tra đất gần rễ."},
            {title:"Có trái chín",message:"Có 1/3 trái chín.",action:"Kiểm tra màu trái.",level:"info"}
          ];
          render({...original,alerts,advice:alerts.map(a=>a.action)});
          const shown=$("priorityTitle").textContent===alerts[0].title &&
            $("alerts").textContent.includes("24%") && $("alerts").querySelectorAll(".alert").length===1 &&
            $("advice").lastChild.textContent==="2. "+alerts[1].action && $("careTabCount").textContent==="2";
          render({...original,alerts:[],advice:[]});
          const cleared=$("careTabCount").hidden && !$("alerts").textContent.includes("24%");
          render(original);
          return shown && cleared;
        })()`),'Care priority, matching guidance and recovery');
      } else {
        await evaluate('document.getElementById("tab-review").click();window.showReviewPane("image")');
        for(let i=0;i<20&&await evaluate('document.getElementById("draw").disabled');i++)await delay(100);
        if(!await evaluate('document.getElementById("draw").disabled')) {
          await evaluate(`document.getElementById('draw').click();
            for(const [x,y] of [[.2,.2],[.4,.2],[.4,.4]]) {
              const canvas=document.getElementById('overlay'),r=canvas.getBoundingClientRect();
              canvas.dispatchEvent(new MouseEvent('click',{clientX:r.left+r.width*x,clientY:r.top+r.height*y,bubbles:true}));
            }
            window.showReviewPane('labels');document.getElementById('tab-train').click();
            document.getElementById('tab-review').click();window.showReviewPane('image');`);
          await delay(30);
          assert.equal(await evaluate('draft.length'),3,'Unsaved polygon lost');
          assert((await evaluate('document.getElementById("overlay").getBoundingClientRect().width'))>30);
          assert(await evaluate(`(async()=>{
            const first=$("items").firstChild;await loadQueue();
            return first===$("items").firstChild && draft.length===3;
          })()`),'Unchanged queue replaced while editing');
          await evaluate('document.getElementById("cancel").click()');
        }
        if(await evaluate('queue.some(row=>row.missing_image&&row.status==="pending")')){
          await evaluate('selectItem(queue.find(row=>row.missing_image&&row.status==="pending").id)');
          for(let i=0;i<30 && !await evaluate('$("imageEmpty").textContent.includes("Khôi phục")');i++)await delay(50);
          assert(await evaluate('$("approve").disabled && !$("reject").disabled && $("imageEmpty").textContent.includes("Khôi phục")'));
        }
      }
      assert.deepEqual(exceptions,[]);
      console.log(`PASS ${route} ${width}x${height}: tabs, keyboard, viewport, local draft`);
    }
  }
  await send('Target.closeTarget',{targetId});
} finally {
  clearTimeout(guard);ws?.close();
  try { execFileSync('taskkill',['/PID',String(child.pid),'/T','/F'],{stdio:'ignore'}); } catch { child.kill(); }
  await delay(250);
  assert.equal(path.dirname(path.resolve(profile)),path.resolve(os.tmpdir()));
  assert(path.basename(profile).startsWith('plant-dashboard-test-'));
  try {
    fs.rmSync(profile,{recursive:true,force:true,maxRetries:20,retryDelay:250});
  } catch (error) {
    if (!['EBUSY','ENOTEMPTY'].includes(error.code)) throw error;
    console.warn(`Edge is still releasing its temporary profile: ${profile}`);
  }
}
