let queue=[], queueLoaded=false, current=null, masks=[], selected=-1, drawing=false, draft=[], busy=false, loadSerial=0;
let trainingBusy=false;
let trainingMode="camera";

function notice(message=""){ $("notice").textContent=message; $("notice").hidden=!message; }
const timeFormat=new Intl.DateTimeFormat("vi-VN",{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit"});
const nextPending=()=>queue.find(row=>row.status==="pending"&&!row.missing_image);
const reasonTitle=item=>item.missing_image?"Thiếu ảnh gốc":item.reason==="manual"?"Ảnh bạn lưu":item.reason==="no_detection"?"Chưa có nhận diện":"Điểm nhận diện thấp";
function setBusy(value){
  busy=value;
  $("capture").disabled=busy;
  $("reject").disabled=busy||!current;
  $("approve").disabled=busy||!current||$("imageWrap").hidden;
}

async function loadQueue(selectId=null){
  try{
    const data=await request("/api/learning");
    const changed=!queueLoaded||JSON.stringify(data.items)!==JSON.stringify(queue);
    queue=data.items;queueLoaded=true;
    $("queueCount").textContent=String(data.counts.pending);
    const missing=queue.filter(row=>row.status==="pending"&&row.missing_image).length;
    const mode=!data.auto_capture?"Tự chọn tắt":data.counts.pending>=data.limit?"Đầy hàng đợi":"Tự chọn bật";
    $("autoState").textContent=mode+(missing?` · Thiếu ${missing} ảnh gốc`:"");
    if(data.error)notice(`Thu ảnh tự động: ${data.error}`);
    if(changed)renderQueue();
    if(selectId)await selectItem(selectId);
    else if(!current){const first=nextPending();if(first)await selectItem(first.id);}
  }catch(error){if(!queueLoaded)$("items").textContent="Không tải được hàng đợi.";notice(error.message);}
}
function renderQueue(){
  const list=$("items");list.replaceChildren();
  const visible=queue.filter(item=>item.status===$("filter").value);
  if(!visible.length){const p=document.createElement("p");p.className="empty";p.textContent=$("filter").value==="pending"?"Chưa có ảnh cần duyệt.":"Chưa có ảnh ở trạng thái này.";list.append(p);return;}
  for(const item of visible){
    const button=document.createElement("button");button.type="button";button.className="item"+(item.id===current?.id?" selected":"");
    const title=document.createElement("strong");title.textContent=reasonTitle(item);
    const small=document.createElement("small");small.textContent=`${timeFormat.format(new Date(item.captured_at))} · ${item.context||item.source}`;
    button.dataset.id=item.id;button.append(title,small);button.addEventListener("click",()=>selectItem(item.id));list.append(button);
  }
}
async function selectItem(id){
  const serial=++loadSerial;
  try{
    const item=await request(`/api/learning/${encodeURIComponent(id)}`);
    if(serial!==loadSerial)return;
    current=item;masks=structuredClone(item.masks);selected=-1;drawing=false;draft=[];
    window.showReviewPane?.("image");
    $("context").value=item.context||"";$("context").disabled=false;
    $("imageTitle").textContent=reasonTitle(item);
    $("imageState").textContent={pending:"Chờ duyệt",approved:"Đã duyệt",rejected:"Đã loại"}[item.status];
    $("imageWrap").hidden=true;$("imageEmpty").hidden=false;$("imageEmpty").textContent="Đang mở ảnh…";
    $("photo").onload=()=>{if(serial!==loadSerial)return;$("imageWrap").hidden=false;$("imageEmpty").hidden=true;$("overlay").width=item.width;$("overlay").height=item.height;fitImage();renderMasks();renderImage();$("draw").disabled=false;setBusy(busy);};
    $("photo").onerror=()=>{
      if(serial!==loadSerial)return;
      $("imageEmpty").textContent="Không mở được ảnh gốc. Khôi phục ảnh hoặc chọn Loại ảnh trong Nhãn.";
      setBusy(busy);
    };
    $("draw").disabled=true;setBusy(busy);
    $("photo").src=`/api/learning/${encodeURIComponent(id)}/image`;
    $("items").querySelector(".selected")?.classList.remove("selected");
    $("items").querySelector(`[data-id="${CSS.escape(id)}"]`)?.classList.add("selected");
    renderMasks();
    notice();
  }catch(error){notice(error.message);}
}
function fitImage(){
  if(!current)return;
  const stage=$("imageStage");
  if(stage.clientWidth<=30||stage.clientHeight<=30)return;
  const scale=Math.min((stage.clientWidth-30)/current.width,(stage.clientHeight-30)/current.height,1.5);
  $("imageWrap").style.width=`${Math.max(1,current.width*scale)}px`;
  $("imageWrap").style.height=`${Math.max(1,current.height*scale)}px`;
}
function renderTools(){
  $("draw").hidden=drawing;$("finish").hidden=!drawing;$("cancel").hidden=!drawing;
  $("drawHint").hidden=!drawing;
  $("drawHint").textContent=drawing?`${draft.length} điểm`:"";
  $("maskClass").disabled=!current||(!drawing&&selected<0);
  $("remove").disabled=!current||selected<0||drawing;
}
function renderMasks(){
  const list=$("masks");list.replaceChildren();$("maskCount").textContent=`${masks.length} mask`;
  if(!masks.length){const p=document.createElement("p");p.className="empty";p.textContent="Chưa có mask.";list.append(p);}
  masks.forEach((mask,index)=>{
    const button=document.createElement("button");button.type="button";button.className="mask"+(index===selected?" selected":"");
    button.textContent=`${index+1}. ${LABELS[mask.label]||mask.label}`;
    const small=document.createElement("small");small.textContent=mask.confidence==null?"Bạn vẽ":`AI gợi ý · ${Math.round(mask.confidence*100)}%`;
    button.append(small);button.addEventListener("click",()=>{selected=index;$("maskClass").value=mask.label;renderMasks();renderImage();});list.append(button);
  });
  renderTools();
}
function polygonPath(ctx,points){ctx.beginPath();points.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));ctx.closePath();}
function renderImage(){
  if(!current)return;
  const canvas=$("overlay"),ctx=canvas.getContext("2d");ctx.clearRect(0,0,canvas.width,canvas.height);
  masks.forEach((mask,index)=>{
    polygonPath(ctx,mask.points);ctx.fillStyle=(COLORS[mask.label]||"#ddd")+"55";ctx.fill();
    ctx.strokeStyle=index===selected?"#ffffff":COLORS[mask.label]||"#ddd";ctx.lineWidth=index===selected?3:2;ctx.stroke();
    if(index===selected){ctx.fillStyle="#fff";for(const [x,y] of mask.points){ctx.beginPath();ctx.arc(x,y,3,0,Math.PI*2);ctx.fill();}}
  });
  if(draft.length){ctx.beginPath();draft.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));ctx.strokeStyle="#ffffff";ctx.lineWidth=2;ctx.stroke();ctx.fillStyle="#ffffff";for(const [x,y] of draft){ctx.beginPath();ctx.arc(x,y,4,0,Math.PI*2);ctx.fill();}}
}
function imagePoint(event){const rect=$("overlay").getBoundingClientRect();return [Math.max(0,Math.min(current.width-1,(event.clientX-rect.left)*current.width/rect.width)),Math.max(0,Math.min(current.height-1,(event.clientY-rect.top)*current.height/rect.height))];}
$("overlay").addEventListener("click",event=>{
  if(!current)return;
  const point=imagePoint(event),ctx=$("overlay").getContext("2d");
  if(drawing){draft.push(point);renderImage();renderTools();return;}
  selected=-1;for(let i=masks.length-1;i>=0;i--){polygonPath(ctx,masks[i].points);if(ctx.isPointInPath(...point)){selected=i;break;}}
  if(selected>=0)$("maskClass").value=masks[selected].label;
  renderMasks();renderImage();
});
$("draw").addEventListener("click",()=>{if(!current)return;drawing=true;selected=-1;draft=[];$("maskClass").disabled=false;renderMasks();renderImage();});
$("finish").addEventListener("click",()=>{
  if(draft.length<3){notice("Cần ít nhất ba điểm để tạo mask.");return;}
  const area=Math.abs(draft.reduce((sum,[x,y],i)=>{const next=draft[(i+1)%draft.length];return sum+x*next[1]-next[0]*y;},0))/2;
  if(area<4){notice("Polygon quá nhỏ; vẽ lại quanh đối tượng.");return;}
  masks.push({label:$("maskClass").value,confidence:null,points:draft});selected=masks.length-1;drawing=false;draft=[];
  renderMasks();renderImage();notice();
});
$("cancel").addEventListener("click",()=>{drawing=false;draft=[];renderTools();renderImage();});
$("maskClass").addEventListener("change",()=>{if(selected>=0&&!drawing){masks[selected].label=$("maskClass").value;renderMasks();renderImage();}});
$("remove").addEventListener("click",()=>{if(selected<0)return;masks.splice(selected,1);selected=-1;renderMasks();renderImage();});
$("filter").addEventListener("change",renderQueue);
window.addEventListener("resize",fitImage);
window.addEventListener("workspace:change",fitImage);
window.addEventListener("keydown",event=>{if(event.key==="Escape"&&drawing){drawing=false;draft=[];renderTools();renderImage();}});

async function saveReview(status){
  if(!current||busy||(status==="approved"&&$("imageWrap").hidden))return;
  if(drawing){notice("Hoàn tất hoặc hủy polygon đang vẽ trước khi duyệt.");return;}
  setBusy(true);
  try{
    const item=await request(`/api/learning/${encodeURIComponent(current.id)}/review`,{status,masks,context:$("context").value});
    current=item;notice();
    await loadQueue();const next=nextPending();
    if(next&&$("filter").value==="pending")await selectItem(next.id);else await selectItem(item.id);
  }catch(error){notice(error.message);}finally{setBusy(false);}
}
$("approve").addEventListener("click",()=>saveReview("approved"));
$("reject").addEventListener("click",()=>saveReview("rejected"));
$("capture").addEventListener("click",async()=>{
  if(busy)return;setBusy(true);
  try{const item=await request("/api/learning/capture",{});$("filter").value="pending";await loadQueue(item.id);notice();}
  catch(error){notice(error.message);}finally{setBusy(false);}
});
async function loadTraining(){
  try{
    const job=await request("/api/learning/train");
    const running=job.state==="running";
    trainingMode=job.ready?"camera":"smoke";
    $("train").textContent=job.ready?"Train và kiểm tra · tối đa 5 phút":"Thử pipeline với bộ gốc · tối đa 5 phút";
    $("train").disabled=running||trainingBusy||(!job.ready&&!job.can_run_smoke);
    $("trainState").textContent=running
      ?`Đang train và kiểm tra · ${job.elapsed_s}/${job.limit_s} giây`
      :job.state==="completed"
        ?job.mode==="smoke"?"Đã huấn luyện thử.":"Đã đánh giá ứng viên."
        :job.state==="failed"||job.state==="timed_out"
          ?job.message
          :job.ready
            ?`${job.train_images} ảnh train · ${job.test_images} ảnh kiểm tra từ phiên khác.`
            :job.readiness;
    const result=$("trainResult");
    const key=JSON.stringify([job.job_id,job.state,job.result,job.log_tail]);
    if(result.dataset.key===key)return;
    result.dataset.key=key;result.replaceChildren();result.hidden=true;
    if(job.result){
      result.hidden=false;
      const score=document.createElement("p");
      score.textContent=`${job.result.mode==="smoke"?"Thử pipeline · ":"Ảnh camera · "}Mask mAP50–95 trên ${job.result.holdout_images} ảnh: hiện tại ${job.result.baseline.mask_map50_95} → ứng viên ${job.result.candidate.mask_map50_95} (${job.result.mask_map_delta>=0?"+":""}${job.result.mask_map_delta}).`;
      result.append(score);
    }else if(job.log_tail){
      result.hidden=false;
      const details=document.createElement("details");const title=document.createElement("summary");title.textContent="Xem lỗi huấn luyện";
      const log=document.createElement("pre");log.textContent=job.log_tail;details.append(title,log);result.append(details);
    }
  }catch(error){$("train").disabled=true;$("trainState").textContent=`Không đọc được trạng thái train: ${error.message}`;}
}
$("train").addEventListener("click",async()=>{
  if(trainingBusy)return;trainingBusy=true;$("train").disabled=true;
  try{await request("/api/learning/train",{mode:trainingMode});await loadTraining();}
  catch(error){$("trainState").textContent=error.message;}
  finally{trainingBusy=false;}
});
for(const label of Object.keys(LABELS)){const option=document.createElement("option");option.value=label;option.textContent=LABELS[label];$("maskClass").append(option);}
loadQueue();
loadTraining();
setInterval(()=>{if(!document.hidden&&!busy&&!drawing)loadQueue();},10000);
function refreshTraining(){if(!document.hidden&&!$("learning-train").hidden)loadTraining();}
window.addEventListener("workspace:change",refreshTraining);
setInterval(refreshTraining,3000);
