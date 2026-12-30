const STAGES = {unknown:"Chưa xác định",seedling:"Cây con",vegetative:"Phát triển lá",flowering:"Ra hoa",fruiting:"Đang nuôi trái",ripening:"Trái chuyển màu",harvest_ready:"Có trái chín",harvest_peak:"Đợt chín rộ trong ảnh"};
let lastFrame = -1;
let controlBusy = false;
let lastDeviceReady = false;
let cameraSourceInitialized = false;
let cameraBusy = false;
let cameraFormError = "";
let refreshing = false;
let refreshQueued = false;
let presenting = false;
let live = null;
let selectedSimulation = "";

const simulationCases = [
  {id:"stable",name:"Điều kiện ổn định"},
  {id:"dry-soil",name:"Đất khô"},
  {id:"hot-air",name:"Nhiệt độ cao"},
  {id:"humid-air",name:"Không khí ẩm, cần kiểm tra lá"},
  {id:"low-light",name:"Ánh sáng thấp, ảnh mờ"},
  {id:"combined-stress",name:"Đất khô và nóng"}
];
let simulationRequest = 0;
let simulationBusy = false;
let simulationHeartbeatBusy = false;
let simulationFailed = false;

function priority(title, text, warn=true){
  if(!changed($("priorityTitle"),[title,text,warn]))return;
  $("priorityTitle").textContent=title;
  $("priorityText").textContent=text;
  $("priorityTitle").parentElement.classList.toggle("warning",warn);
}

function explain(s){
  const first=s.alerts?.[0];
  if(first && first.level!=="info")return priority(first.title,first.action);
  if(s.camera!=="đang quan sát")return priority("Chưa có ảnh mới","Kiểm tra kết nối và nhấn Camera ở thanh trên để chọn nguồn.");
  if(!s.model_loaded)return priority("Chưa bật nhận diện","Đã có hình ảnh. Kiểm tra cấu hình mô hình AI trên máy tính.");
  if(s.image_quality==="soft")return priority("Ảnh hơi mờ","Đang tăng độ nét để tìm lá bất thường. Hãy kiểm tra lại tiêu cự.");
  if(first)return priority(first.title,first.action,false);
  priority("Đang theo dõi","Chưa có cảnh báo mới. Tiếp tục quan sát cả những lá ngoài khung hình.",false);
}
function sourceFields(){
  const network=$("cameraSourceType").value==="url";
  $("cameraIndexField").hidden=network;
  $("cameraUrlField").hidden=!network;
  $("cameraIndex").disabled=network;
  $("cameraUrl").disabled=!network;
  cameraFormError="";
}
function renderCameraSource(s){
  if(!cameraSourceInitialized && s.camera_source_kind){
    $("cameraSourceType").value=s.camera_source_kind||"index";
    if(s.camera_source_index!==null)$("cameraIndex").value=String(s.camera_source_index);
    sourceFields();
    cameraSourceInitialized=true;
  }
  $("switchCamera").disabled=cameraBusy||s.camera_switching;
  const notice=$("cameraSourceStatus");
  notice.textContent=cameraFormError||s.camera_switch_error||(s.camera_switching?"Đang chuyển camera…":"");
  notice.hidden=!notice.textContent;
  notice.classList.toggle("error",Boolean(cameraFormError||s.camera_switch_error));
}
function badge(id, text, state) { const el=$(id); el.textContent=text; el.className=`badge ${state||""}`; }
const formats=[0,1].map(d=>new Intl.NumberFormat("vi-VN",{minimumFractionDigits:d,maximumFractionDigits:d}));
function reading(id, value, unit, digits=1) { $(id).textContent=typeof value==="number"?`${formats[digits].format(value)} ${unit}`:"—"; }
const rendered=new WeakMap();
function changed(el,items){
  const key=JSON.stringify(items);
  if(rendered.get(el)===key)return false;
  rendered.set(el,key);
  return true;
}
function renderCare(alerts, advice){
  const count=alerts.length;
  $("alertCount").textContent=count;
  $("careTabCount").textContent=count;
  $("careTabCount").hidden=!count;
  for(const [id,items] of [["alerts",alerts],["advice",advice]]){
    const el=$(id);
    if(!changed(el,[items,id==="advice"?count:0]))continue;
    el.replaceChildren();
    if(!items.length){
      const empty=document.createElement("p");
      empty.className="empty-copy";
      empty.textContent=id==="alerts"?"Chưa có cảnh báo.":"Đang chờ dữ liệu.";
      el.append(empty);
    }
    items.forEach((item,index)=>{
      const row=document.createElement("div");
      row.className="report-item";
      if(id==="alerts"){
        if(item.level!=="info")row.classList.add("alert");
        const title=document.createElement("strong");
        title.textContent=(index+1)+". "+item.title;
        row.append(title,document.createTextNode(item.message));
      }else{
        row.textContent=(index<count?(index+1)+". ":"")+item;
      }
      el.append(row);
    });
  }
}
function renderControl(c){
  const manual=c.mode==="manual";
  $("manualMode").setAttribute("aria-pressed",String(manual));
  $("autoMode").setAttribute("aria-pressed",String(!manual));
  $("autoMode").textContent=manual?"Bật tự động":"Tự động đang bật";
  $("manualMode").disabled=controlBusy;
  $("autoMode").disabled=controlBusy||!c.ready;
  const model=c.soil_gpio===7?"Mô hình 1 · GPIO7":c.soil_gpio===18?"Mô hình 2 · GPIO18":"Chưa xác nhận chân đất";
  $("stationModel").textContent=c.ready?"ESP32-S3 · "+model:"ESP32-S3";
  const labels={offline:"Chưa kết nối",unsupported:"Cần cập nhật firmware",fault:"Lỗi điều khiển",starting:"Chờ ESP xác nhận",on:"ESP báo bật",stopping:"Đang chờ tắt",off:"Đã tắt"};
  const names={pump:"Bơm nước",nutrient:"Bơm dinh dưỡng",fan:"Quạt"};
  const busy=controlBusy||!c.ready||!manual||c.requested_motor!=="off"||!["off","unknown"].includes(c.motor_state);
  for(const [motor,name] of Object.entries(names)){
    const state=c.ready?c[motor+"_state"]:"offline";
    const value=$(motor+"State"), button=$(motor+"Button");
    value.textContent=labels[state]||"Chưa xác định";
    value.dataset.state=state||"unknown";
    const wait=Math.ceil(c["manual_"+motor+"_wait_s"]||0);
    button.disabled=busy||wait>0||(motor==="nutrient"&&state!=="off");
    button.textContent=name+(wait>0?" · chờ "+wait+" giây":" · 2 giây");
  }
  $("offButton").disabled=controlBusy||(!c.ready&&manual);
  const selected=c.hardware_error?.motor||(names[c.motor_state]?c.motor_state:c.requested_motor);
  if(!c.ready)$("motorState").textContent="Chưa kết nối";
  else if(names[selected])$("motorState").textContent=names[selected]+" · "+$(selected+"State").textContent;
  else $("motorState").textContent=c.motor_state==="off"?"Đã tắt · ESP xác nhận":"Chờ phản hồi motor";
  if(!c.ready&&lastDeviceReady){$("controlNotice").textContent="Mất kết nối ESP32-S3; hệ thống đã về thủ công.";$("controlNotice").classList.add("error");$("controlNotice").hidden=false;}
  else if(c.ready&&!lastDeviceReady){$("controlNotice").textContent="";$("controlNotice").hidden=true;$("controlNotice").classList.remove("error");}
  if(c.ready&&c.hardware_error){
    const reason={cooldown:"Cần chờ 10 giây giữa hai lần bơm dinh dưỡng.",boot_held:"Nút BOOT đang được giữ.",pwm_attach:"Không khởi tạo được PWM trên chân EN.",pwm_write:"Không ghi được mức PWM ra chân EN."}[c.hardware_error.reason]||"ESP báo lỗi điều khiển.";
    $("controlNotice").textContent=c.hardware_error.reason==="no_ack"
      ?"ESP32 chưa xác nhận lệnh. Tự động đã tắt. Kiểm tra motor và kết nối trước khi tiếp tục."
      :`${names[c.hardware_error.motor]}: ${reason} Motor đã được tắt.`;
    $("controlNotice").classList.add("error");$("controlNotice").hidden=false;
  }
  lastDeviceReady=c.ready;
}
let lastImageAt = 0, fastUntil = 0;
function render(s){
  if(presenting)return;
  live=s;
  $("simulationAction").hidden=true;
  $("simulationAdvice").hidden=true;
  explain(s);
  $("controlHelp").textContent=s.soil_percent==null?"Chưa có độ ẩm đất hợp lệ. Tưới tự động chưa sẵn sàng.":"Kiểm tra bơm và quạt trước khi bật tự động.";
  $("controlHelp").textContent+=" Bơm dinh dưỡng chỉ chạy thủ công.";
  $("cameraTitle").textContent="Camera trực tiếp";
  $("cameraImage").classList.remove("blur-example");
  $("demoToggle").disabled=controlBusy||cameraBusy||s.camera_switching||s.control?.mode==="auto"||s.control?.remaining_s>0||["pump","fan","nutrient"].includes(s.control?.motor_state);
  $("demoToggle").title=$("demoToggle").disabled?"Chờ thiết bị dừng và về thủ công để mô phỏng.":"Dữ liệu tình huống mô phỏng; camera vẫn trực tiếp.";
  renderCameraSource(s);
  badge("cameraBadge",`Camera · ${s.camera}`,s.camera==="đang quan sát"?"ok":"warn");
  $("cameraLive").textContent=s.camera_switching?"ĐANG CHUYỂN":s.camera==="đang quan sát"?"TRỰC TIẾP":"CHƯA CÓ ẢNH";
  $("cameraLive").classList.toggle("active",s.camera==="đang quan sát");
  const link = s.esp32_transport === "wifi" ? "Wi-Fi" : s.esp32_transport === "usb" ? "USB" : "—";
  const ready = s.control?.ready;
  const status = !s.esp32_transport ? "Mất máy chủ" : !ready ? "Chưa kết nối" : s.sensor ? "Có dữ liệu" : "Chờ số đo";
  badge("deviceBadge", "ESP32 · " + status, ready && s.sensor ? "ok" : "warn");
  $("boardLink").textContent = link + " · " + status;
  $("boardSensor").textContent = ready && s.control.soil_gpio != null
    ? "Cảm biến đất · GPIO" + s.control.soil_gpio : "Chưa xác nhận chân cảm biến đất";
  $("boardMode").textContent = !ready ? "Chờ phản hồi từ bo" :
    "Chế độ · " + (s.control.mode === "auto" ? "Tự động" : "Thủ công");
  $("activeCamera").textContent = [s.camera_source_label || "Chưa xác định nguồn",
    s.camera_resolution?.join(" × ")].filter(Boolean).join(" · ");
  if(s.control)renderControl(s.control);
  $("updatedAt").textContent=new Date(s.time).toLocaleTimeString("vi-VN");
  $("growthStage").textContent=STAGES[s.growth_stage]||"Chưa xác định";
  const hasCounts=s.model_loaded&&s.camera==="đang quan sát"&&s.image_quality!=="low";
  const counts=s.visual_counts||{};
  $("seasonPhase").textContent=hasCounts?"Hoa và trái trong ảnh":"Chưa có kết quả nhận diện";
  $("ripeShare").textContent=hasCounts&&typeof s.ripe_share_pct==="number"?`${s.ripe_share_pct}% trái chín`:"—";
  for(const [id,label] of [["flowerCount","chili_flower"],["unripeCount","chili_unripe"],["turningCount","chili_turning"],["ripeCount","chili_ripe"]])$(id).textContent=hasCounts?(counts[label]||0):"—";
  $("frameCount").textContent=s.camera_source_label||"";

  const goodFrame=s.camera==="đang quan sát"&&s.frame_id>0;
  $("snapshot").hidden=!goodFrame||s.camera_switching;
  $("quality").textContent=!goodFrame?"Chưa có ảnh mới":({low:"Thiếu chi tiết · Tạm dừng AI",soft:"Ảnh hơi mờ · Hỗ trợ làm nét",normal:"Đang nhận diện trong khung hình"})[s.image_quality]||"Chỉ xem camera";
  if (goodFrame && !$("observe").hidden && s.frame_id !== lastFrame) {
    const now = performance.now();
    if (lastImageAt && now - lastImageAt < 160) fastUntil = now + 1000;
    lastImageAt = now;
    $("cameraImage").src = `/camera.jpg?v=${s.frame_id}`;
    lastFrame = s.frame_id;
  }
  $("cameraImage").hidden=!goodFrame;$("cameraEmpty").hidden=goodFrame;
  $("cameraEmpty").querySelector("strong").textContent=s.camera_error||"Đang chờ khung hình";
  const sensor=s.sensor||{};
  reading("temperature",sensor.temperature_c,"°C");reading("humidity",sensor.humidity_pct,"%");reading("lux",sensor.lux,"lx",0);
  if(typeof s.soil_percent==="number")reading("soil",s.soil_percent,"%");else $("soil").textContent=sensor.soil_adc==null?"—":"Chưa hiệu chuẩn";
  const detectionCounts=new Map();for(const item of s.display_observations||s.visual_observations||[])if(item.label!=="healthy")detectionCounts.set(item.label,(detectionCounts.get(item.label)||0)+1);
  const legend=$("classLegend");if(changed(legend,[...detectionCounts])){legend.replaceChildren();legend.hidden=false;for(const label of Object.keys(LABELS).filter(key=>key!=="healthy")){const count=detectionCounts.get(label)??"—";const item=document.createElement("span");item.className="legend-item";const swatch=document.createElement("span");swatch.className="legend-swatch";swatch.style.backgroundColor=COLORS[label]||"#ddd";item.append(swatch,document.createTextNode(`${LABELS[label]||label} · ${count}`));legend.append(item);}}
  renderCare(s.alerts||[],s.advice||[]);
}
async function showSimulation(id){
  const selected=simulationCases.find(item=>item.id===id);
  if(!selected)throw new RangeError(`Tình huống mô phỏng không hợp lệ: ${id}`);
  selectedSimulation=id;
  simulationFailed=false;
  const requestId=++simulationRequest;
  simulationBusy=true;
  $("simulationSelect").disabled=true;
  $("demoToggle").disabled=true;
  $("tourStep").textContent=selected.name;
  $("cameraImage").classList.remove("blur-example");
  renderSimulationCamera(live||{});
  $("snapshot").hidden=true;
  $("classLegend").hidden=true;
  rendered.delete($("classLegend"));
  $("simulationStatus").textContent="Đang tăng dần số đo và bật điều khiển tự động…";
  $("simulationAction").hidden=true;
  $("simulationAdvice").hidden=true;
  priority("Đang khởi chạy mô phỏng", "Đang đưa số đo tình huống vào luồng điều khiển tự động.", false);
  try{
    const result=await request("/api/simulation",{scenario:id});
    if(!presenting||requestId!==simulationRequest)return;
    if(result.id!==id||!result.sensor||!result.simulation?.active)
      throw new Error("Phản hồi mô phỏng không đúng định dạng.");
    $("tourStep").textContent=result.name;
    $("simulationNotice").textContent=
      `Mục tiêu sau 30 giây · Đất ${result.soil_percent}% · ${result.sensor.temperature_c}°C · ${result.sensor.humidity_pct}% không khí. Số đo hiện tại sẽ tăng dần; ESP32 xác nhận khi bơm hoặc quạt chạy.`;
    $("simulationAction").hidden=false;
    $("simulationAdvice").hidden=false;
    await refresh();
  }catch(error){
    if(!presenting||requestId!==simulationRequest)return;
    $("simulationStatus").textContent=`Không chạy được mô phỏng: ${error.message}`;
    $("simulationAction").hidden=true;
    $("simulationAdvice").hidden=true;
    priority("Không chạy được mô phỏng",error.message,true);
    selectedSimulation="";
    $("simulationSelect").value="";
    simulationFailed=true;
  }finally{
    if(presenting&&requestId===simulationRequest){
      simulationBusy=false;
      $("simulationSelect").disabled=false;
      $("demoToggle").disabled=false;
    }
  }
}
function renderSimulationCamera(s){
  $("cameraTitle").textContent="Camera trực tiếp";
  $("cameraImage").alt="Ảnh camera trực tiếp của cây ớt";
  $("cameraImage").classList.remove("blur-example");
  const goodFrame=s.camera==="đang quan sát"&&s.frame_id>0;
  if(goodFrame&&s.frame_id!==lastFrame){
    $("cameraImage").src=`/camera.jpg?v=${s.frame_id}`;
    lastFrame=s.frame_id;
  }
  $("cameraImage").hidden=!goodFrame;
  $("cameraEmpty").hidden=goodFrame;
  $("cameraEmpty").querySelector("strong").textContent=goodFrame
    ?"Đang chờ khung hình":s.camera_error||"Đang chờ camera trực tiếp";
  $("cameraLive").textContent=s.camera_switching?"ĐANG CHUYỂN":
    goodFrame?"TRỰC TIẾP":"CHƯA CÓ ẢNH";
  $("cameraLive").classList.toggle("active",goodFrame);
  $("frameCount").textContent=goodFrame?`ẢNH THẬT · ${s.frame_id}`:"ĐANG CHỜ CAMERA";
  $("quality").textContent=!goodFrame?"Chưa có ảnh camera trực tiếp":
    ({low:"Thiếu chi tiết · Tạm dừng AI",soft:"Ảnh hơi mờ · Hỗ trợ làm nét",
      normal:"Đang nhận diện trong khung hình"})[s.image_quality]||"Chỉ xem camera";
  $("growthStage").textContent=STAGES[s.growth_stage]||"Chưa xác định";
  const hasCounts=s.model_loaded&&goodFrame&&s.image_quality!=="low";
  const counts=s.visual_counts||{};
  const fruitTotal=(counts.chili_unripe||0)+(counts.chili_turning||0)+(counts.chili_ripe||0);
  $("seasonPhase").textContent=hasCounts?"Hoa và trái trong camera trực tiếp":"Chưa có kết quả camera trực tiếp";
  $("ripeShare").textContent=hasCounts&&typeof s.ripe_share_pct==="number"
    ?`${s.ripe_share_pct}% trái chín`:"—";
  for(const [key,id] of [["chili_flower","flowerCount"],["chili_unripe","unripeCount"],
    ["chili_turning","turningCount"],["chili_ripe","ripeCount"]])
    $(id).textContent=hasCounts?(counts[key]||0):"—";
  const sensor=s.sensor||{};
  reading("temperature",sensor.temperature_c,"°C");
  reading("humidity",sensor.humidity_pct,"%");
  reading("lux",sensor.lux,"lx",0);
  if(typeof s.soil_percent==="number")reading("soil",s.soil_percent,"%");
  else $("soil").textContent="—";
  if(s.simulation?.active){
    const percent=Math.round(s.simulation.progress*100);
    const scenarioName=simulationCases.find(item=>item.id===s.simulation.scenario)?.name||"tình huống";
    $("simulationStatus").textContent=percent<100
      ?`Đang tăng dần môi trường · ${percent}% · ${scenarioName} · tự động`
      :`Đã đạt mức kịch bản · 100% · ${scenarioName} · tự động`;
    const control=s.control||{};
    const motors={pump:"Bơm nước",fan:"Quạt",nutrient:"Bơm dinh dưỡng"};
    const running=motors[control.motor_state];
    const requested=motors[control.requested_motor];
    const confirmedRunning=requested&&control.motor_state===control.requested_motor;
    $("simulationMotor").textContent=confirmedRunning
      ?`${requested} · ESP32 báo đang chạy`
      :requested?`${requested} · đang chờ ESP32`
      :running?`${running} · đang chờ ESP32 báo đã dừng`
      :s.management?.priority
        ?`${motors[s.management.priority.toLowerCase()]} · đủ điều kiện`
        :"Chưa có thiết bị cần chạy";
    const alert=s.alerts?.find(item=>item.level!=="info")||s.alerts?.[0];
    if(requested)priority(`${requested} đã được kích hoạt tự động`,alert?.message||(confirmedRunning?"ESP32 đã xác nhận đang chạy.":"Đang chờ ESP xác nhận lệnh."),true);
    else if(running)priority(`${running} đang dừng sau xung tự động`,alert?.message||"Đang chờ ESP xác nhận đã dừng.",true);
    else if(s.management?.priority){
      const next=motors[s.management.priority.toLowerCase()]||s.management.priority;
      priority(`${next} được Brain đề xuất theo số đo hiện tại`,alert?.message||"Đã vượt ngưỡng điều khiển.",true);
    }else{
      priority("Đang theo dõi môi trường",alert?.message||"Chưa có thiết bị cần chạy theo số đo hiện tại.",alert?.level!=="info");
    }
    $("simulationRuntime").textContent=confirmedRunning
      ?`${requested}: ESP32 đã xác nhận đang chạy.`
      :requested?`${requested}: lệnh đã gửi, chờ ESP xác nhận.`
      :running?`${running}: đang dừng sau xung tự động.`
      :control.mode==="auto"&&s.management?.priority
        ?`Brain đang theo dõi; ${motors[s.management.priority.toLowerCase()]||s.management.priority} là thiết bị ưu tiên kế tiếp.`
        :"Brain đang theo dõi; hiện chưa cần chạy motor.";
    const scores=s.management?.scores;
    if(scores){
      $("simulationScore").textContent=
        `Nhu cầu hiện tại · Bơm ${scores.PUMP??"—"} · Quạt ${scores.FAN??"—"}`;
    }
    $("simulationRules").textContent=s.scenarios?.length
      ?`Kịch bản từ camera và môi trường: ${s.scenarios.join(", ")}`
      :"Chưa có kịch bản cảnh báo từ camera và môi trường.";
    const adviceList=$("simulationAdvice").querySelector("ul");
    const advice=s.advice||[];
    if(changed(adviceList,advice)){
      adviceList.replaceChildren();
      for(const text of advice){
        const item=document.createElement("li");
        item.textContent=text;
        adviceList.append(item);
      }
    }
  }else if(presenting&&selectedSimulation&&!simulationBusy&&!simulationFailed){
    selectedSimulation="";
    $("simulationSelect").value="";
    $("simulationStatus").textContent="Mô phỏng đã dừng. Chọn lại tình huống để khởi chạy.";
    $("simulationRuntime").textContent="Thiết bị đang ở chế độ thủ công.";
  }else if(presenting&&!selectedSimulation&&!simulationFailed){
    $("simulationStatus").textContent="Camera trực tiếp. Chọn tình huống để bắt đầu.";
  }
}
async function refresh(){
  if(refreshing){refreshQueued=true;return;}
  refreshing=true;
  try{
    const status=await request("/api/status");
    live=status;
    if(presenting)renderSimulationCamera(status);
    else render(status);
  }
  catch(error){
    if(presenting){
      live=null;
      renderSimulationCamera({camera:"mất kết nối",camera_error:error.message});
      $("simulationStatus").textContent=`Mất kết nối máy chủ: ${error.message}`;
    }else{
      render({camera:"mất kết nối",time:Date.now(),
              alerts:[{title:"Mất kết nối máy chủ",message:"Không có dữ liệu mới để đánh giá cây."}],
              advice:["Kiểm tra Plant Monitor trên máy tính và chờ kết nối lại."],control:{mode:"manual",ready:false}});
      live=null;
      $("updatedAt").textContent="—";
      priority("Mất kết nối máy chủ","Kiểm tra Plant Monitor trên máy tính.");
      lastFrame=-1;
    }
  } finally {
    refreshing=false;
    if(refreshQueued){refreshQueued=false;await refresh();}
  }
}
async function sendControl(command){
  if(presenting||!live||controlBusy)return;
  controlBusy=true;
  for(const id of ["manualMode","autoMode","pumpButton","nutrientButton","fanButton","offButton"])$(id).disabled=true;
  try{
    await request("/api/control",command);
    $("controlNotice").classList.remove("error");
    $("controlNotice").textContent="";$("controlNotice").hidden=true;
  }catch(error){$("controlNotice").classList.add("error");$("controlNotice").textContent=error.message;$("controlNotice").hidden=false;}
  finally{controlBusy=false;await refresh();}
}
async function switchCamera(event){
  event.preventDefault();
  if(presenting||!live||cameraBusy)return;
  const isUrl=$("cameraSourceType").value==="url";
  const source=isUrl?$("cameraUrl").value.trim():Number($("cameraIndex").value);
  if(isUrl&&!source){cameraFormError="Nhập URL luồng camera trước khi chuyển.";$("cameraSourceStatus").textContent=cameraFormError;$("cameraSourceStatus").classList.add("error");$("cameraSourceStatus").hidden=false;return;}
  cameraBusy=true;cameraFormError="";$("switchCamera").disabled=true;
  try{
    const result=await request("/api/camera",{source});
    $("cameraSourceStatus").textContent=result.switching?"Đang chuyển camera…":"";
    lastFrame=-1;
  }catch(error){cameraFormError=error.message;$("cameraSourceStatus").textContent=cameraFormError;$("cameraSourceStatus").classList.add("error");$("cameraSourceStatus").hidden=false;}
  finally{cameraBusy=false;await refresh();}
}
$("cameraSourceType").addEventListener("change",sourceFields);
$("cameraIndex").addEventListener("change",()=>{cameraFormError="";});
$("cameraUrl").addEventListener("input",()=>{cameraFormError="";});
$("cameraSourceForm").addEventListener("submit",switchCamera);
for(const id of ["manualMode","autoMode"])$(id).addEventListener("click",()=>sendControl({mode:id==="autoMode"?"auto":"manual"}));
for(const id of ["pumpButton","nutrientButton","fanButton","offButton"])$(id).addEventListener("click",()=>sendControl({action:$(id).dataset.action}));
$("cameraImage").addEventListener("error",()=>{$("cameraImage").hidden=true;$("cameraEmpty").hidden=false;$("cameraEmpty").querySelector("strong").textContent="Chưa tải được ảnh camera";});
$("seeCare").onclick=()=>$("tab-care").click();
$("simulationSelect").addEventListener("change",()=>{
  $("observe").scrollTop=0;
  if($("simulationSelect").value)showSimulation($("simulationSelect").value);
});
$("demoToggle").onclick=async()=>{
  if(simulationBusy||controlBusy||cameraBusy)return;
  if(presenting){
    $("demoToggle").disabled=true;
    $("simulationStatus").textContent="Đang dừng mô phỏng và đưa bộ điều khiển về thủ công…";
    try{await request("/api/simulation/stop",{});}
    catch(error){
      $("simulationStatus").textContent=`Không dừng được mô phỏng: ${error.message}`;
      $("demoToggle").disabled=false;
      return;
    }
  }
  presenting=!presenting;
  $("observe").scrollTop=0;
  $("demoToggle").title=presenting?"Trở về dữ liệu trực tiếp":"Mô phỏng tình huống với camera trực tiếp.";
  $("tab-observe").click();
  document.querySelector(".workspace-tabs").hidden=presenting;
  $("tour").hidden=!presenting;
  $("demoToggle").setAttribute("aria-pressed",String(presenting));
  $("demoToggle").textContent=presenting?"Thoát mô phỏng":"▶ Mô phỏng tình huống";
  for(const id of ["cameraBadge","deviceBadge","updatedAt","seeCare"])$(id).hidden=presenting;
  $("classLegend").hidden=true;
  rendered.delete($("classLegend"));
  $("snapshot").hidden=true;
  $("devices").inert=$("source").inert=presenting;
  if(presenting){
    selectedSimulation="";
    simulationFailed=false;
    $("simulationSelect").value="";
    $("simulationSelect").disabled=false;
    $("tourStep").textContent="";
    $("simulationAction").hidden=true;
    $("simulationAdvice").hidden=true;
    renderSimulationCamera(live||{});
    $("simulationStatus").textContent="Camera trực tiếp. Chọn tình huống để bắt đầu.";
  }else{
    simulationRequest++;
    selectedSimulation="";
    simulationFailed=false;
    lastFrame=-1;
    $("cameraImage").alt="Camera cây ớt";
    $("cameraImage").classList.remove("blur-example");
    $("simulationAction").hidden=true;
    $("simulationAdvice").hidden=true;
    $("simulationSelect").value="";
    $("simulationSelect").disabled=false;
    render({camera:"đang kết nối",time:Date.now(),control:{mode:"manual",ready:false}});
    live=null;
    await refresh();
  }
};
for (const id of ["cameraBadge", "deviceBadge"]) {
  const button = $(id);
  const panel = $(button.getAttribute("popovertarget"));
  function positionPanel() {
    if (!panel.matches(":popover-open")) return;
    const box = button.getBoundingClientRect();
    const top = Math.min(box.bottom + 6, innerHeight / 2);
    panel.style.top = top + "px";
    panel.style.maxHeight = (innerHeight - top - 10) + "px";
    panel.style.left = Math.max(10, box.right - panel.offsetWidth) + "px";
  }
  panel.addEventListener("toggle", positionPanel);
  window.addEventListener("resize", positionPanel);
}
$("openDevices").onclick = () => {
  $("boardInfo").hidePopover();
  $("tab-control").click();
};

let nextRefresh;
function pollStatus() {
  clearTimeout(nextRefresh);
  if (document.hidden) return;
  refresh();
  let delay = $("devices").hidden ? 500 : 200;
  if (!$("observe").hidden) delay = performance.now() < fastUntil ? 33 : 100;
  nextRefresh = setTimeout(pollStatus, delay);
}
document.addEventListener("visibilitychange", pollStatus);
window.addEventListener("workspace:change", pollStatus);
pollStatus();
setInterval(async()=>{
  if(document.hidden||!presenting||simulationBusy||!live?.simulation?.active||simulationHeartbeatBusy)return;
  simulationHeartbeatBusy=true;
  try{await request("/api/simulation/heartbeat",{});}
  catch(error){$("simulationStatus").textContent=`Mất kết nối điều khiển mô phỏng: ${error.message}`;}
  finally{simulationHeartbeatBusy=false;}
},2000);

(() => {
  const metrics = {flowers:"Hoa", fruits:"Tổng trái", ripe:"Trái chín",
    soil:"Độ ẩm đất (%)", temp:"Nhiệt độ (°C)", humidity:"Độ ẩm không khí (%)"};
  let events = [];
  function draw(canvas, days, key) {
    const width = canvas.clientWidth;
    if (!width) return;
    const scale = window.devicePixelRatio || 1;
    canvas.width = width * scale;
    canvas.height = 132 * scale;
    const ctx = canvas.getContext("2d");
    ctx.scale(scale, scale);
    ctx.textAlign = "center";
    ctx.font = (width < 340 ? 10 : 13) + "px Segoe UI";
    const values = days.map(day => day[key]).filter(Number.isFinite);
    const low = Math.min(0, ...values), high = Math.max(1, ...values);
    const step = width / Math.max(1, days.length);
    const tickEvery = Math.ceil(days.length / (width < 400 ? 4 : 7));
    ctx.fillStyle = "#b6c8bb";
    if (!values.length) {
      ctx.fillText("Chưa có dữ liệu", width / 2, 70);
      return;
    }
    for (const y of [34, 66, 98]) ctx.fillRect(0,y,width,0.25);
    let last = null, lastX = null;
    days.forEach((day, i) => {
      const x = step * (i + 0.5);
      ctx.fillStyle = "#b6c8bb";
      const showLabel = i === days.length - 1 ||
        (i % tickEvery === 0 && days.length - 1 - i >= tickEvery / 2);
      if (showLabel) ctx.fillText(day.label, Math.max(24, Math.min(width - 24, x)), 124);
      const value = day[key];
      if (!Number.isFinite(value)) {
        last = lastX = null;
        return;
      }
      const y = 98 - 64 * (value - low) / (high - low);
      ctx.fillStyle = ctx.strokeStyle = "#d7f590";
      ctx.lineWidth = 2;
      if (last !== null) {
        ctx.beginPath();
        ctx.moveTo(lastX, last);
        ctx.lineTo(x,y);
        ctx.stroke();
      }
      ctx.beginPath();
      ctx.arc(x,y,days.length > 12 ? 2.5 : 4,0,2*Math.PI);
      ctx.fill();
      if (showLabel) ctx.fillText(value, x, y-11);
      last = y;lastX = x;
    });
  }

  function showEvents() {
    const kind = $("eventFilter").value;
    const rows = events.filter(event => !kind || event.kind === kind);
    $("eventRows").replaceChildren(...rows.map(event => {
      const row = document.createElement("article");
      row.className = event.kind;
      const stamp = document.createElement("time");
      stamp.textContent = event.time + (event.kind === "warning" ? " · Cảnh báo" : " · Hoạt động");
      row.append(stamp, event.message);
      return row;
    }));
    if (!rows.length) $("eventRows").textContent = "Chưa có sự kiện.";
  }

  let points = [], loading = false;
  const observer = new ResizeObserver(entries => {
    for (const {target} of entries) draw(target, points, target.dataset.key);
  });
  for (const [key, title] of Object.entries(metrics)) {
    const card = document.createElement("article");
    const heading = document.createElement("h3");
    heading.textContent = title;
    const chart = document.createElement("canvas");
    chart.dataset.key = key;
    card.append(heading, chart);
    $("trends").append(card);
    observer.observe(chart);
  }
  async function refresh() {
    if ($("gardenHistory").hidden || loading) return;
    loading = true;
    const range = $("historyRange").value;
    try {
      const data = await request(`/api/history?range=${range}`);
      if (range !== $("historyRange").value) return;
      if (data.error) throw new Error(data.error);
      points = data.days;
      events = data.events;
      for (const chart of $("trends").querySelectorAll("canvas")) {
        const key = chart.dataset.key;
        chart.setAttribute("aria-label", metrics[key] + " " + points.map(day => day.label+" "+(day[key]??"—")).join(", "));
        draw(chart, points, key);
      }
      showEvents();
    } catch (error) {
      $("eventRows").textContent = "Không tải được lịch sử. " + error.message;
    } finally {
      loading = false;
      if (range !== $("historyRange").value) refresh();
    }
  }
  $("historyRange").onchange = refresh;
  $("eventFilter").onchange = showEvents;
  window.addEventListener("workspace:change", refresh);
  setInterval(refresh, 5000);
})();
