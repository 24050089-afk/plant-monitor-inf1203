const tests = [
  { id: "usb", name: "USB / ESP32", lead: "Xác nhận board ESP32-S3 phản hồi qua CH343 ở 115200 baud.", pins: [["Kết nối", "USB → máy tính"], ["Tốc độ", "115200 baud"]], steps: ["Cắm cáp dữ liệu USB và nạp sketch SmartGardenTester.ino.", "Bấm Kết nối ESP32 và chọn cổng CH343.", "Board trả lời HELLO,SMART_GARDEN để xác nhận đúng firmware."], actions: [["hello", "Gửi HELLO"]] },
  { id: "aht", name: "AHT20 / DHT20", lead: "Đọc nhiệt độ và độ ẩm không khí trên bus I²C.", pins: [["VCC / GND", "3V3 / GND"], ["SDA / SCL", "GPIO8 / GPIO9"], ["Địa chỉ", "0x38"]], steps: ["Quét I²C để thấy địa chỉ 0x38.", "Kiểm tra hai số đo cập nhật ở khu vực Live.", "Cầm cảm biến vài giây: nhiệt độ thường thay đổi dần."], actions: [["scan", "Quét lại I²C"]] },
  { id: "light", name: "BH1750", lead: "Đọc cường độ ánh sáng với đơn vị lux.", pins: [["VCC / GND", "3V3 / GND"], ["SDA / SCL", "GPIO8 / GPIO9"], ["Địa chỉ", "0x23"]], steps: ["Quét I²C để thấy địa chỉ 0x23.", "Che cảm biến rồi chiếu sáng trở lại.", "Số lux cần giảm khi che và tăng khi chiếu sáng."], actions: [["scan", "Quét lại I²C"]] },
  { id: "oled", name: "OLED SSD1306", lead: "Kiểm tra màn hình 128×64 và đường truyền I²C.", pins: [["VCC / GND", "3V3 / GND"], ["SDA / SCL", "GPIO8 / GPIO9"], ["Địa chỉ", "0x3C"]], steps: ["Quét I²C để thấy địa chỉ 0x3C.", "Bấm Mẫu hiển thị. Màn hình phải hiện các dải sáng ngang.", "Bấm Xóa màn hình, rồi đánh dấu Đạt nếu hình đúng."], actions: [["oled-test", "Mẫu hiển thị"], ["oled-clear", "Xóa màn hình"]] },
  { id: "soil", name: "Cảm biến đất", lead: "Kiểm tra tín hiệu analog và chiều biến thiên khi đất ướt.", pins: [["VCC / GND", "3V3 / GND"], ["AO", () => `GPIO${soilPin()}`], ["Quy luật", "Ướt hơn → ADC nhỏ hơn"]], steps: ["Để cảm biến khô, bấm Ghi mức khô.", "Đưa đầu dò vào đất ướt hoặc môi trường thử phù hợp rồi bấm Ghi mức ướt.", "Giá trị ướt phải nhỏ hơn giá trị khô theo tài liệu."], actions: [["soil-dry", "Ghi mức khô"], ["soil-wet", "Ghi mức ướt"]] },
  { id: "fan", name: "Quạt DC 5 V", lead: "Kiểm tra kênh A của L298N. Lệnh chạy sẽ tự dừng.", pins: [["ENA / PWM", "GPIO17"], ["IN1 / IN2", "GPIO16 / GPIO15"], ["Đầu ra", "OUT1 / OUT2"]], steps: ["Cấp nguồn 5 V riêng cho L298N, nối chung GND và tháo jumper ENA.", "Đảm bảo quạt có thể quay tự do.", "Bấm Chạy quạt 2 giây; quan sát quạt quay rồi dừng."], actions: [["fan-run", "Chạy quạt 2 giây"], ["all-off", "Tắt tất cả"]] },
  { id: "pump", name: "Bơm DC 5 V", lead: "Kiểm tra kênh B của L298N. Chuẩn bị nước và ống trước khi chạy.", pins: [["ENB / PWM", "GPIO4"], ["IN3 / IN4", "GPIO6 / GPIO5"], ["Đầu ra", "OUT3 / OUT4"]], steps: ["Cấp nguồn 5 V riêng, nối chung GND và tháo jumper ENB.", "Đặt bơm và ống đúng vị trí để nước không chảy vào mạch.", "Bấm Chạy bơm 2 giây; quan sát nước chảy rồi dừng."], actions: [["pump-run", "Chạy bơm 2 giây"], ["all-off", "Tắt tất cả"]] },
  { id: "boot", name: "Nút BOOT / ALL OFF", lead: "Xác nhận nút BOOT trên GPIO0 cắt ngay lệnh điều khiển động cơ.", pins: [["BOOT", "GPIO0"], ["Tác dụng", "ALL OFF"]], steps: ["Bấm nút BOOT trên board khi sketch đang chạy.", "Nhật ký phải hiện BOOT,1 và bơm/quạt về trạng thái tắt.", "Dashboard tự đánh dấu Đạt khi nhận sự kiện BOOT."], actions: [] }
];

const $ = id => document.getElementById(id);
const encoder = new TextEncoder();
let model = sessionStorage.getItem("sg-model") || "1";
let selected = (location.hash || "#usb").slice(1);
if (!tests.some(t => t.id === selected)) selected = "usb";
let results = readSaved("sg-results", { "1": {}, "2": {} });
let calibration = readSaved("sg-calibration", { "1": {}, "2": {} });
let live = { temp: null, humidity: null, lux: null, soil: null };
let port = null, reader = null, receiveTask = null, sendQueue = Promise.resolve(), buffer = "", motorTimer = null;
let connecting = false, helloReceived = false, disconnecting = false;
let logLines = [];

function readSaved(key, fallback) { try { return JSON.parse(sessionStorage.getItem(key)) || fallback; } catch { return fallback; } }
function saveState() { sessionStorage.setItem("sg-results", JSON.stringify(results)); sessionStorage.setItem("sg-calibration", JSON.stringify(calibration)); }
function soilPin() { return model === "1" ? 7 : 18; }
function connected() { return !!port && !!port.readable; }
function ready() { return connected() && helloReceived; }
function status(id) { return results[model]?.[id] || "untested"; }
function setStatus(id, value, automatic = false) { if (automatic && status(id) === "fail") return; if (status(id) === value) return; results[model][id] = value; saveState(); renderNav(); renderDetail(); }
function setNotice(message, error = false) { $("notice").textContent = message; $("notice").classList.toggle("error", error); }
function addLog(line, prefix = "←") { logLines.push(`${new Date().toLocaleTimeString("vi-VN")} ${prefix} ${line}`); if (logLines.length > 80) logLines.shift(); $("log").textContent = logLines.join("\n"); $("logCount").textContent = `${logLines.length} dòng`; $("log").scrollTop = $("log").scrollHeight; }
function renderNav() { $("testNav").innerHTML = tests.map((t, i) => { const s = status(t.id); const symbol = s === "pass" ? "✓" : s === "fail" ? "!" : "·"; return `<a href="#${t.id}" class="test-link ${selected === t.id ? "active" : ""}" ${selected === t.id ? 'aria-current="page"' : ""}><span class="number">${String(i + 1).padStart(2, "0")}</span><span class="name">${t.name}</span><span class="status-symbol ${s}" aria-label="${s === "pass" ? "Đạt" : s === "fail" ? "Cần xem" : "Chưa thử"}">${symbol}</span></a>`; }).join(""); $("progressText").textContent = `${tests.filter(t => status(t.id) === "pass").length}/8 đạt`; }
function renderDetail() {
  const t = tests.find(x => x.id === selected) || tests[0]; const i = tests.indexOf(t) + 1; const s = status(t.id); const label = s === "pass" ? "Đạt" : s === "fail" ? "Cần xem" : "Chưa thử";
  let extra = "";
  if (t.id === "soil") { const c = calibration[model]; extra = `<div class="calibration"><div>Mức khô<strong>${c.dry ?? "—"}</strong></div><div>Mức ướt<strong>${c.wet ?? "—"}</strong></div></div><p class="detail-hint">${c.dry != null && c.wet != null ? (c.wet < c.dry ? "Đúng chiều: giá trị ướt nhỏ hơn giá trị khô." : "Chưa đúng chiều: kiểm tra dây AO và vị trí đầu dò.") : "Ghi cả hai mức để đối chiếu. Chưa có ngưỡng độ ẩm chuẩn trong tài liệu."}</p>`; }
  if (t.id === "fan" || t.id === "pump") extra = `<div class="live-note">Nguồn động cơ 5 V ≥ 2 A, chung GND với ESP32. Lệnh PWM mức 180/255, tối đa 2 giây từ dashboard và 3 giây tại firmware.</div>`;
  const actions = t.actions.map(([a, label]) => `<button class="button ${a === "all-off" ? "button-danger" : "button-outline"}" type="button" data-action="${a}" ${(ready() || ((a === "hello" || a === "all-off") && connected())) ? "" : "disabled"}>${label}</button>`).join("");
  $("testDetail").innerHTML = `<div class="detail-top"><span class="detail-index">TEST ${String(i).padStart(2, "0")} / 08</span><span class="detail-status ${s}">${label}</span></div><h2>${t.name}</h2><p class="detail-lead">${t.lead}</p><div class="detail-block"><h3>Chân cần kiểm tra</h3><div class="pin-list">${t.pins.map(([name, pin]) => `<div class="pin-item"><span>${name}</span><code>${typeof pin === "function" ? pin() : pin}</code></div>`).join("")}</div></div><div class="detail-block"><h3>Trình tự</h3><ol>${t.steps.map(step => `<li>${step}</li>`).join("")}</ol>${extra}</div>${actions ? `<div class="detail-block"><h3>Thao tác</h3><div class="detail-actions">${actions}</div></div>` : ""}<div class="detail-block"><h3>Kết quả quan sát</h3><p>Đánh dấu sau khi kiểm tra trên mạch thực.</p><div class="result-actions"><button type="button" data-result="pass" class="${s === "pass" ? "selected" : ""}">Đạt</button><button type="button" data-result="fail" class="${s === "fail" ? "selected fail" : ""}">Cần xem</button></div></div>`;
}
function renderReadings() { $("temperature").textContent = live.temp == null ? "—" : `${live.temp.toFixed(1)} °C`; $("humidity").textContent = live.humidity == null ? "—" : `${live.humidity.toFixed(1)} %`; $("lux").textContent = live.lux == null ? "—" : `${Math.round(live.lux)} lx`; $("soil").textContent = live.soil == null ? "—" : `${live.soil}`; $("soilPinLabel").textContent = `AO → GPIO${soilPin()}`; $("soilPinWire").textContent = `GPIO${soilPin()}`; }
function updateConnection() {
  const open = connected();
  $("connectionBadge").textContent = open ? (helloReceived ? "ESP32 đã phản hồi" : "Cổng mở · chờ ESP32") : "Chưa kết nối";
  $("connectionBadge").classList.toggle("connected", open && helloReceived);
  $("connectButton").disabled = connecting;
  $("connectButton").textContent = connecting ? "Đang mở cổng…" : open ? "Ngắt kết nối" : "Kết nối ESP32";
  $("scanButton").disabled = !ready();
  renderDetail();
}

async function send(command) { if (!connected()) { setNotice("Chưa có kết nối USB serial.", true); return; } addLog(command, "→"); sendQueue = sendQueue.then(async () => { const writer = port.writable.getWriter(); try { await writer.write(encoder.encode(command + "\n")); } finally { writer.releaseLock(); } }).catch(err => setNotice(`Không gửi được lệnh: ${err.message}`, true)); await sendQueue; }
function parseValue(x) { const n = Number(x); return Number.isFinite(n) ? n : null; }
function onLine(line) {
  if (!line) return; addLog(line); const p = line.split(","); const kind = p[0];
  if (kind === "HELLO" && p[1] === "SMART_GARDEN") {
    const firstReply = !helloReceived;
    helloReceived = true;
    updateConnection();
    setStatus("usb", "pass", true);
    setNotice(`Đã nhận firmware Smart Garden Tester. Đang dùng mô hình ${model}.`);
    if (firstReply) {
      void send(`MODEL,${model}`);
      void send("SCAN");
      void send("STREAM,1");
    }
  }
  if (kind === "SCAN") { const found = p.slice(1).map(x => x.toUpperCase()); if (!found.includes("38")) setNotice("Không thấy AHT20/DHT20 tại 0x38. Kiểm tra 3V3, GND, SDA và SCL.", true); else setNotice(`I²C tìm thấy: ${found.length ? found.map(x => "0x" + x).join(", ") : "không có thiết bị"}.`); }
  if (kind === "DATA" && p.length >= 5) { const [temp, humidity, lux, soil] = p.slice(1, 5).map(parseValue); live = { temp, humidity, lux, soil }; renderReadings(); if (temp != null && temp >= -50 && temp <= 150 && humidity != null && humidity >= 0 && humidity <= 100) setStatus("aht", "pass", true); if (lux != null && lux >= 0 && lux <= 100000) setStatus("light", "pass", true); }
  if (kind === "BOOT" && p[1] === "1") { setStatus("boot", "pass", true); setNotice("Đã nhận BOOT: bơm và quạt được lệnh tắt."); }
  if (kind === "ERR") setNotice(`ESP32 báo lỗi: ${p.slice(1).join(", ")}`, true);
}
async function readLoop() {
  const activePort = port;
  const activeReader = activePort.readable.getReader();
  const decoder = new TextDecoder();
  reader = activeReader;
  let failure = null;
  try {
    while (true) {
      const { value, done } = await activeReader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let end;
      while ((end = buffer.indexOf("\n")) >= 0) {
        onLine(buffer.slice(0, end).trim());
        buffer = buffer.slice(end + 1);
      }
    }
  } catch (err) {
    failure = err;
  } finally {
    try { activeReader.releaseLock(); } catch {}
    if (reader === activeReader) reader = null;
    if (port === activePort && !disconnecting) {
      port = null;
      receiveTask = null;
      helloReceived = false;
      clearTimeout(motorTimer);
      live = { temp: null, humidity: null, lux: null, soil: null };
      renderReadings();
      updateConnection();
      setNotice(failure ? `Luồng serial đã dừng: ${failure.message}. Kiểm tra USB rồi kết nối lại.` : "Luồng serial đã kết thúc. Kiểm tra USB rồi kết nối lại.", true);
      try { await sendQueue; await activePort.close(); } catch {}
    }
  }
}
async function connect() {
  if (connecting) return;
  if (port) { await disconnect(); return; }
  if (!("serial" in navigator)) {
    setNotice("Trình duyệt không hỗ trợ Web Serial. Hãy mở trang bằng Chrome hoặc Edge trên máy tính qua localhost.", true);
    return;
  }
  let candidate = null;
  connecting = true;
  updateConnection();
  try {
    candidate = await navigator.serial.requestPort();
    await candidate.open({ baudRate: 115200 });
    try { await candidate.setSignals({ dataTerminalReady: false, requestToSend: false }); } catch {}
    port = candidate;
    helloReceived = false;
    buffer = "";
    receiveTask = readLoop();
    setNotice("Cổng serial đã mở. Đang đợi firmware Smart Garden phản hồi.");
    for (let attempt = 0; attempt < 6 && port === candidate && !helloReceived; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 900));
      if (port !== candidate || helloReceived) break;
      await send("HELLO");
    }
    if (port === candidate && !helloReceived) {
      setNotice("Cổng đã mở nhưng ESP32 không trả lời sau nhiều lần gửi HELLO. Kiểm tra đúng cổng CH343 và nhấn RESET/EN trên board rồi thử lại.", true);
    }
  } catch (err) {
    if (candidate) { try { await candidate.close(); } catch {} }
    if (port === candidate) port = null;
    helloReceived = false;
    if (err.name !== "NotFoundError") setNotice(`Không mở được cổng serial. Hãy đóng Serial Monitor/Plotter và các tab dashboard khác đang dùng cổng, rồi thử lại. Chi tiết: ${err.message}`, true);
  } finally {
    connecting = false;
    updateConnection();
  }
}
async function disconnect() {
  clearTimeout(motorTimer);
  if (!port) return;
  disconnecting = true;
  const old = port;
  try {
    if (connected()) {
      await send("ALL_OFF");
      await send("STREAM,0");
    }
    if (reader) await reader.cancel();
    if (receiveTask) await receiveTask;
  } catch (err) {
    setNotice(`Không đóng được luồng serial: ${err.message}`, true);
  } finally {
    try { await old.close(); } catch {}
    port = null;
    reader = null;
    receiveTask = null;
    helloReceived = false;
    disconnecting = false;
    live = { temp: null, humidity: null, lux: null, soil: null };
    renderReadings();
    updateConnection();
    setNotice("Đã ngắt kết nối ESP32.");
  }
}
async function runMotor(which) { clearTimeout(motorTimer); await send("ALL_OFF"); await send(`${which},180`); setNotice(`${which === "FAN" ? "Quạt" : "Bơm"} đang chạy 2 giây. Quan sát trên mạch thực.`); motorTimer = setTimeout(async () => { await send("ALL_OFF"); setNotice("Đã gửi ALL OFF. Hãy đánh dấu kết quả quan sát."); }, 2000); }
async function action(name) { switch (name) { case "hello": await send("HELLO"); break; case "scan": await send("SCAN"); break; case "oled-test": await send("OLED,TEST"); break; case "oled-clear": await send("OLED,CLEAR"); break; case "soil-dry": case "soil-wet": if (live.soil == null) { setNotice("Chưa có giá trị ADC từ cảm biến đất.", true); return; } calibration[model][name === "soil-dry" ? "dry" : "wet"] = live.soil; saveState(); renderDetail(); if (calibration[model].dry != null && calibration[model].wet != null && calibration[model].wet < calibration[model].dry) setStatus("soil", "pass", true); break; case "fan-run": await runMotor("FAN"); break; case "pump-run": await runMotor("PUMP"); break; case "all-off": clearTimeout(motorTimer); await send("ALL_OFF"); setNotice("Đã gửi ALL OFF."); break; } }

$("model").value = model; renderNav(); renderDetail(); renderReadings(); updateConnection();
$("model").addEventListener("change", async e => { clearTimeout(motorTimer); if (connected()) await send("ALL_OFF"); model = e.target.value; sessionStorage.setItem("sg-model", model); live = { temp: null, humidity: null, lux: null, soil: null }; renderReadings(); renderNav(); renderDetail(); setNotice(`Đã chọn mô hình ${model}: cảm biến đất ở GPIO${soilPin()}.`); if (ready()) { await send(`MODEL,${model}`); await send("SCAN"); } });
$("connectButton").addEventListener("click", connect);
$("scanButton").addEventListener("click", async () => { await send("SCAN"); await send("STATUS"); });
$("resetButton").addEventListener("click", () => { results[model] = {}; calibration[model] = {}; saveState(); renderNav(); renderDetail(); setNotice(`Đã xóa kết quả của mô hình ${model} trong phiên này.`); });
$("testDetail").addEventListener("click", e => { const a = e.target.closest("[data-action]"); if (a) action(a.dataset.action); const r = e.target.closest("[data-result]"); if (r) setStatus(selected, r.dataset.result); });
window.addEventListener("hashchange", () => { const id = location.hash.slice(1); if (tests.some(t => t.id === id)) { selected = id; renderNav(); renderDetail(); if (matchMedia("(max-width: 850px)").matches) $("testDetail").scrollIntoView({ block: "start", behavior: "smooth" }); } });
if ("serial" in navigator) navigator.serial.addEventListener("disconnect", e => { if (e.port === port) { port = null; reader = null; helloReceived = false; clearTimeout(motorTimer); live = { temp: null, humidity: null, lux: null, soil: null }; renderReadings(); updateConnection(); setNotice("ESP32 đã bị rút khỏi máy tính.", true); } });
