"""One-time direct USB provisioning. The network password is never written to disk."""
import ipaddress
import json
from pathlib import Path
import secrets
import socket
import time
import tkinter as tk
from tkinter import messagebox, ttk
import serial
from serial.tools.list_ports import comports
from plant_monitor.wifi_link import KEY_FILE

CONFIG = Path(__file__).with_name("config.json")


def local_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return ""


def exchange(port, request, expected):
    port.write(request + b"\n")
    end = time.monotonic() + 3
    while time.monotonic() < end:
        if port.readline(256).strip().startswith(expected):
            return
    raise ValueError("ESP32 chưa xác nhận. Kiểm tra cổng USB trực tiếp và firmware Wi-Fi.")


def save(wifi):
    try:
        config = json.loads(CONFIG.read_text(encoding="utf8"))
        target = port_name.get()
        if target not in ports():
            raise ValueError("Chọn cổng USB trực tiếp của ESP32-S3 rồi thử lại.")
        if wifi:
            network = ssid.get().encode()
            password = secret.get().encode()
            host = ipaddress.IPv4Address(address.get().strip())
            if not 1 <= len(network) <= 32 or not 8 <= len(password) <= 63:
                raise ValueError("Tên mạng dài 1–32 byte, mật khẩu dài 8–63 byte.")
            if not any(host in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
                raise ValueError("Cần IPv4 nội bộ của máy tính.")
            if not KEY_FILE.exists():
                with KEY_FILE.open("x", encoding="ascii") as f:
                    f.write(secrets.token_hex(32))
            key = KEY_FILE.read_text(encoding="ascii").strip()
            if len(key) != 64 or not all(ch in "0123456789abcdef" for ch in key):
                raise ValueError("Tệp ghép nối .esp32-key không hợp lệ.")
            request = f"WIFI,{network.hex()},{password.hex()},{host},{key}".encode()
        else:
            request = b"WIRED"
        with serial.Serial(target,115200,timeout=.25,write_timeout=2) as port:
            time.sleep(.4)
            exchange(port,b"INFO",b"PLANT-WIFI/1 ")
            exchange(port,request,b"SAVED")
        config["esp32_transport"] = "wifi" if wifi else "usb"
        draft = CONFIG.with_suffix(".wifi.tmp")
        draft.write_text(json.dumps(config, ensure_ascii=False, indent=2)+"\n",encoding="utf8")
        draft.replace(CONFIG)
        secret.set("")
        messagebox.showinfo("Smart Garden", "ESP32 đã lưu cấu hình. Hãy mở lại start-monitor.cmd nếu web đang chạy.")
        root.destroy()
    except (ValueError, OSError) as exc:
        messagebox.showerror("Chưa lưu được", str(exc))


def ports():
    return [p.device for p in comports() if (p.vid,p.pid)==(0x303a,0x1001)]


if __name__ == "__main__":
    root = tk.Tk()
    root.title("Smart Garden · Ghép nối ESP32")
    root.resizable(False,False)
    pane = ttk.Frame(root,padding=22)
    pane.pack()
    ttk.Label(pane,text="Kết nối ESP32 qua Wi-Fi",font=("Segoe UI",15,"bold")).grid(row=0,columnspan=2,sticky="w")
    ttk.Label(pane,text="Dùng mạng 2,4 GHz chung với máy tính. Giữ cáp USB và ngắt nguồn bơm khi lưu.",wraplength=420).grid(row=1,columnspan=2,pady=(6,16),sticky="w")
    detected = ports()
    port_name = tk.StringVar(value=detected[0] if len(detected)==1 else "")
    ssid,secret,address = tk.StringVar(),tk.StringVar(),tk.StringVar(value=local_ip())
    for row,(label,var) in enumerate([("Cổng USB",port_name),("Tên Wi-Fi",ssid),("Mật khẩu Wi-Fi",secret),("IPv4 máy tính",address)],2):
        ttk.Label(pane,text=label).grid(row=row,column=0,sticky="w",padx=(0,12),pady=7)
        field = ttk.Entry(pane,textvariable=var,width=34,show="*" if row==4 else "")
        field.grid(row=row,column=1,sticky="ew")
        if row==3:
            field.focus_set()
    ttk.Label(pane,text="Mật khẩu chỉ gửi qua USB cho bo. Không gửi mật khẩu vào chat.").grid(row=6,columnspan=2,pady=12)
    ttk.Button(pane,text="Về UART",command=lambda:save(False)).grid(row=7,column=0,sticky="w")
    ttk.Button(pane,text="Lưu Wi-Fi vào ESP32",command=lambda:save(True)).grid(row=7,column=1,sticky="e")
    root.attributes("-topmost", True)
    root.after(1800,lambda:root.attributes("-topmost",False))
    root.mainloop()
